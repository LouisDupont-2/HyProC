import tkinter as tk
import copy
from tkinter import filedialog, messagebox,ttk
import periodictable
import json
from matplotlib.figure import Figure
import numpy as np
from matplotlib.backends.backend_tkagg import (FigureCanvasTkAgg,NavigationToolbar2Tk)
import os
from pathlib import Path
import subprocess
import sys
import time
from datetime import datetime
from decimal import Decimal, InvalidOperation
import threading
import traceback
from typing import Literal

from .class_models import Layer, Target
from .settings_config import ensure_settings
from . import UI_geometry
from . import calc_stopping
from . import calc_curve
from .resources import find_resource
from .simulation import _simulate, charge_state, energy_values, projectile_arguments
from .simulation_io import load_simulation, make_target, save_simulation, validate_physics, validate_temperature
from .dialog_energy_range import EnergyRangeDialog
from .dialog_settings import SettingsDialog
from .dialog_reaction import ReactionDialog
from .dialog_import import CurveImportDialog
from .dialog_charge_state import ChargeStateDialog
from .curve_import import read_curve_tables, validate_curve

STRAGGLING_MODELS = ("None", "Rud", "Rud corr", "Bohr")
STANDARD_AREAL_DENSITY = 1500.0

# Main GUI application
class GUI_App(tk.Tk):
    def __init__(self, *, settings_path: Path | None = None):
        super().__init__()

        self.settings_path = ensure_settings(settings_path)
        self.timestamp = datetime.now().strftime("%Y-%m-%d %H-%M-%S")

        self.title("HyProC")
        self.geometry("850x900")

        self.style = ttk.Style(self)

        # Define your custom styles
        self.style.configure("Default.TButton", background="#f0f0f0", foreground="black")
        self.style.configure("Working.TButton", background="orange", foreground="black")

        self.Z2_profile = None

        self.runNbr = 0

        self.target = Target()
        self.selected_layer_index = 0
        self.selected_el_index = 0

        self.std_target = Target(areal_density=STANDARD_AREAL_DENSITY)
        self.selected_Std_index = 0

        self.start_ctr = 0
        self.visible_count = 9
        self.chi_val=[]
        self.chi_energy_bounds_history: list[tuple[float | None, float | None] | None] = []
        self.target_history: list[Target | None] = []
        self._manual_k_original_value = None
        self._manual_k_display_value = None

        UI_geometry.create_widgets(self)
        self.canvas1.mpl_connect("button_press_event", self.on_chi_history_click)
        self.canvas.mpl_connect("button_press_event", self.on_exc_legend_click)
        self.reload_reaction_settings()
        self._initialize_standard_controls()
        self.refresh_layer_list()
        self.refresh_element_list() 
        self.refresh_Std_list()
        self.rescale_excitation_curve()
        self.update_chi_plot()
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    def _post_run_menu(self)->None:
        x = self.run_menu_button.winfo_rootx()
        y = self.run_menu_button.winfo_rooty() + self.run_menu_button.winfo_height()
        self.run_menu.post(x, y)    

    def _initialize_standard_controls(self)->None:
        def descendants(widget):
            for child in widget.winfo_children():
                yield child
                yield from descendants(child)

        self._standard_widgets = [
            *descendants(self.std_frame),
            *descendants(self.Std_frame),
        ]
        self._manual_k_exempt_widgets = {self.manual_k_label, self.manual_k_entry}
        self._standard_layer_widgets = {
            self.Std_layer_listbox, self.Std_AD_entry, self.Std_add_layer_button,
            self.Std_remove_layer_button, self.Std_up_button, self.Std_down_button,
            self.Std_duplicate_button,
        }
        self.on_manual_k_change()

    def _format_manual_k_display(self, value: str)->str:
        try:
            rounded_value = Decimal(value).quantize(Decimal("0.000000001"))
        except InvalidOperation:
            return value
        formatted_value = format(rounded_value, "f")
        if "." in formatted_value:
            formatted_value = formatted_value.rstrip("0").rstrip(".")
        return formatted_value

    def on_manual_k_key_release(self, event=None)->None:
        if (
            getattr(self, "_manual_k_display_value", None) is not None
            and self.manual_k_entry.get() != self._manual_k_display_value
        ):
            self._manual_k_original_value = None
            self._manual_k_display_value = None
        self.on_manual_k_change()

    def on_manual_k_focus_out(self, event=None)->None:
        current_value = self.manual_k_entry.get()
        if (
            getattr(self, "_manual_k_display_value", None) != current_value
            or getattr(self, "_manual_k_original_value", None) is None
        ):
            self._manual_k_original_value = current_value
            self._manual_k_display_value = self._format_manual_k_display(current_value)
            if self._manual_k_display_value != current_value:
                self.manual_k_entry.delete(0, tk.END)
                self.manual_k_entry.insert(0, self._manual_k_display_value)
        self.on_manual_k_change()

    def on_manual_k_change(self, event=None)->None:
        manual_k_enabled = bool(self.manual_k_entry.get().strip())
        for widget in self._standard_widgets:
            if widget in self._manual_k_exempt_widgets:
                continue
            disabled = manual_k_enabled or widget in self._standard_layer_widgets
            if isinstance(widget, ttk.Widget):
                if disabled:
                    widget.state(["disabled"])
                else:
                    widget.state(["!disabled"])
            elif isinstance(widget, tk.Listbox):
                widget.configure(state="disabled" if disabled else "normal")
        self.std_frame.state(["disabled"] if manual_k_enabled else ["!disabled"])
        self.TargetStd_notebook.tab(
            self.Std_frame,
            state="disabled" if manual_k_enabled else "normal",
        )
    
    def update_chi_plot(self)->None:
        self.ax1.clear()
        visible_values = self.chi_val[self.start_ctr:self.start_ctr + self.visible_count]
        y_positions = range(len(visible_values))

        try:
            min_text = self.chi_energy_min_entry.get().strip()
            max_text = self.chi_energy_max_entry.get().strip()
            current_bounds = (
                float(min_text) if min_text else None,
                float(max_text) if max_text else None,
            )
            if any(value is not None and not np.isfinite(value) for value in current_bounds):
                current_bounds = None
            elif current_bounds[0] is not None and current_bounds[1] is not None and current_bounds[0] > current_bounds[1]:
                current_bounds = None
        except ValueError:
            current_bounds = None

        history_bounds = getattr(self, "chi_energy_bounds_history", [])
        visible_bounds = history_bounds[self.start_ctr:self.start_ctr + self.visible_count]
        bar_colors = [
            "cornflowerblue" if used_bounds is not None and used_bounds == current_bounds else "gray"
            for used_bounds in visible_bounds
        ]
        if len(bar_colors) < len(visible_values):
            bar_colors.extend(["gray"] * (len(visible_values) - len(bar_colors)))

        bars = self.ax1.barh(y_positions, visible_values, color=bar_colors, height=0.8)

        self.ax1.invert_yaxis()
        self.ax1.set_yticks(y_positions)
        self.ax1.set_yticklabels([str(i + self.start_ctr + 1) for i in y_positions])
        self.ax1.set_ylim(self.visible_count - 0.5, -0.5)

        for i, (bar, val) in enumerate(zip(bars, visible_values)):
            self.ax1.text(val + 2, bar.get_y() + bar.get_height() / 2,
                    f"{val}", va='center', ha='left', fontsize=7)

        if len(self.chi_val)==0:
            xmax = 10
        else:
            xmax = max(visible_values) + 10
        self.ax1.set_xlim(0, xmax)
        self.ax1.xaxis.set_visible(False)
        for spine in self.ax1.spines.values():
            spine.set_visible(False)

        # This tightens layout
        #self.figure1.subplots_adjust(left=0.25, right=0.95, top=0.95, bottom=0.05)
        self.canvas1.draw()

    def on_chi_history_click(self, event)->None:
        if event.button != 1 or event.x is None or event.y is None:
            return
        # Use the full canvas width so labels and whitespace beside bars are clickable.
        y = self.ax1.transData.inverted().transform((event.x, event.y))[1]
        row = int(np.floor(y + 0.5))
        index = self.start_ctr + row
        if row < 0 or row >= self.visible_count or index >= len(self.chi_val):
            return
        snapshot = self.target_history[index]
        if snapshot is None:
            messagebox.showinfo("Restore target", f"No target was saved for calculation {index + 1}.")
            return
        if not messagebox.askyesno("Restore target", f"Restore the target from calculation {index + 1}?"):
            return
        self.target = make_target(snapshot)
        self.selected_layer_index = 0
        self.selected_el_index = 0
        self.refresh_layer_list()
        self.refresh_element_list()
        self.TargetStd_notebook.select(self.target_frame)

    def on_chi_energy_bounds_change(self, event=None)->None:
        self.update_exc_plot()
        self.update_chi_plot()

    def scroll_up(self)->None:
        if self.start_ctr > 0:
            self.start_ctr -= 1
            self.update_chi_plot()

    def scroll_down(self)->None:
        if self.start_ctr + self.visible_count < len(self.chi_val):
            self.start_ctr += 1
            self.update_chi_plot()

    def get_chi_energy_bounds(self)->tuple[float | None, float | None] | None:
        try:
            min_text = self.chi_energy_min_entry.get().strip()
            max_text = self.chi_energy_max_entry.get().strip()
            min_energy = float(min_text) if min_text else None
            max_energy = float(max_text) if max_text else None
        except ValueError:
            messagebox.showerror("Invalid chi-squared range", "Enter numeric values for the minimum and maximum energy, or leave either field blank.")
            return None

        if any(value is not None and not np.isfinite(value) for value in (min_energy, max_energy)):
            messagebox.showerror("Invalid chi-squared range", "Energy bounds must be finite numbers.")
            return None
        if min_energy is not None and max_energy is not None and min_energy > max_energy:
            messagebox.showerror("Invalid chi-squared range", "Minimum energy must be less than or equal to maximum energy.")
            return None
        return min_energy, max_energy

    def on_exc_legend_click(self, event)->None:
        """Interactive legend for excitation curve plot. Clicking a legend item toggles visibility of the corresponding curve."""
        legend = self.ax0.get_legend()
        if (legend is None or event.button != 1 or event.x is None or event.y is None
                or getattr(getattr(self, "toolbar", None), "mode", "")):
            return
        renderer = self.canvas.get_renderer()
        bbox = legend.get_window_extent(renderer)
        padding = 5 * self.figure0.dpi / 72
        if not (bbox.x0 - padding <= event.x <= bbox.x1 + padding
                and bbox.y0 - padding <= event.y <= bbox.y1 + padding):
            return
        texts = legend.get_texts()
        if not texts:
            return
        text = min(texts, key=lambda item: abs(
            event.y - (item.get_window_extent(renderer).y0 + item.get_window_extent(renderer).y1) / 2
        ))
        label = text.get_text()
        visible = not self._exc_curve_visibility.get(label, True)
        self._exc_curve_visibility[label] = visible
        for artist in self._exc_curve_artists[label]:
            artist.set_visible(visible)
        text.set_alpha(1.0 if visible else 0.25)
        self.canvas.draw_idle()

    def update_exc_plot(self, event=None, preserve_view: bool = True)->None:
        """Redraw the excitation curve plot, preserving the current view if requested."""
        has_existing_curve = bool(getattr(self, "exp_energy", [])) or bool(getattr(self, "sim_energy", []))
        preserve_view = preserve_view and has_existing_curve
        if preserve_view:
            x_limits = self.ax0.get_xlim()
            y_limits = self.ax0.get_ylim()

        self.ax0.clear()
        
        # Check if experimental curve data is available and valid
        check1 = (
            hasattr(self, 'exp_energy') and hasattr(self, 'ec_yield') and hasattr(self, 'ec_yErr') and
            isinstance(self.exp_energy, list) and isinstance(self.ec_yield, list) and isinstance(self.ec_yErr, list) and
            len(self.exp_energy) > 0 and len(self.ec_yield) > 0 and len(self.ec_yErr) > 0
        )
        
        # Check if simulated curve data is available and valid
        check2 = (
            hasattr(self, 'sim_energy') and hasattr(self, 'sim_curve') and
            isinstance(self.sim_energy, list) and isinstance(self.sim_curve, list) and
            len(self.sim_energy) > 0 and len(self.sim_curve) > 0
        )
        
        if not hasattr(self, "_exc_curve_visibility"):
            self._exc_curve_visibility = {}
        self._exc_curve_artists = {}
        if check1:
            points = self.ax0.scatter(self.exp_energy, self.ec_yield, label='Exp', marker='.', color='tab:blue')
            errorbars = self.ax0.errorbar(self.exp_energy, self.ec_yield, self.ec_yErr, fmt='none', color='tab:blue')
            self._exc_curve_artists['Exp'] = [points, *errorbars.lines[1], *errorbars.lines[2]]
        
        if check2:
            marker = '.' if self.sim_markers_bool.get() else None
            self._exc_curve_artists['Sim'] = self.ax0.plot(self.sim_energy, self.sim_curve, label='Sim', linestyle='--', marker=marker, color='tab:orange')

        legend = self.ax0.legend(loc='best') if check1 or check2 else None
        for label, artists in self._exc_curve_artists.items():
            visible = self._exc_curve_visibility.get(label, True)
            for artist in artists:
                artist.set_visible(visible)
        if legend is not None:
            for text in legend.get_texts():
                text.set_alpha(1.0 if self._exc_curve_visibility.get(text.get_text(), True) else 0.25)
        
        self.ax0.set_xlabel("Energy (keV)")
        self.ax0.set_ylabel("Yield (Count/µC)")
        self.ax0.set_ylim(bottom=0)
        self.ax0.grid(alpha=0.4)
        if preserve_view:
            self.ax0.set_xlim(x_limits)
            self.ax0.set_ylim(y_limits)

        show_bounds = self.show_chi_energy_bounds_bool.get()
        if legend is not None and show_bounds:
            self.canvas.draw()
            renderer = self.canvas.get_renderer()
            legend_bbox = legend.get_window_extent(renderer)
            legend_anchor = legend_bbox.transformed(self.ax0.transAxes.inverted())
            border_padding = (
                legend.borderaxespad
                * legend.prop.get_size_in_points()
                * self.figure0.dpi
                / 72
            )
            legend.set_bbox_to_anchor(
                (
                    legend_anchor.x0 - border_padding / self.ax0.bbox.width,
                    legend_anchor.y0 - border_padding / self.ax0.bbox.height,
                ),
                transform=self.ax0.transAxes,
            )
            legend.set_loc("lower left")

        if show_bounds:
            self.canvas.draw()
            x_limits = self.ax0.get_xlim()
            for entry in (self.chi_energy_min_entry, self.chi_energy_max_entry):
                try:
                    energy_bound = float(entry.get().strip())
                except ValueError:
                    continue
                if np.isfinite(energy_bound):
                    self.ax0.axvline(energy_bound, linestyle=':', color='gray')
            self.ax0.set_xlim(x_limits)

        self.canvas.draw()       

    def rescale_excitation_curve(self)->None:
        self.update_exc_plot(preserve_view=False)

    def update_autoscale_menu_label(self, *_args)->None:
        state = "ON" if self.autoscale_exc_bool.get() else "OFF"
        self.autoscale_menu.entryconfigure(
            self.autoscale_menu_index,
            label=f"Autoscale: {state}"
        )

    def update_sim_markers_menu_label(self, *_args)->None:
        state = "ON" if self.sim_markers_bool.get() else "OFF"
        self.autoscale_menu.entryconfigure(
            self.sim_markers_menu_index,
            label=f"Sim markers: {state}"
        )
        self.update_exc_plot()

    def update_chi_energy_bounds_menu_label(self, *_args)->None:
        state = "ON" if self.show_chi_energy_bounds_bool.get() else "OFF"
        self.autoscale_menu.entryconfigure(
            self.chi_energy_bounds_menu_index,
            label=f"Chi-squared energy bounds: {state}"
        )
        self.update_exc_plot()

    # -------------------------------------------
    # GUI updates in top frames
    @staticmethod
    def _get_listbox_top_index(listbox: tk.Listbox)->int:
        if listbox.size() == 0:
            return 0
        return listbox.nearest(0)

    @staticmethod
    def _restore_listbox_top_index(listbox: tk.Listbox, top_index: int)->None:
        if listbox.size() > 0:
            listbox.yview(min(top_index, listbox.size() - 1))

    def refresh_layer_list(self)->None:
        if self.selected_layer_index >= len(self.target["layers"]):
            self.selected_layer_index = max(0, len(self.target["layers"]) - 1)
        top_index = self._get_listbox_top_index(self.layer_listbox)
        self.layer_listbox.delete(0, tk.END)
        for i, layer in enumerate(self.target["layers"]):
            data = sorted(layer["elements"], key=lambda el: el["percent_at"], reverse=True)
            elements_str = ', '.join(f"{periodictable.elements[el['Z']].symbol}{round(el['percent_at'])}" for el in data)
            self.layer_listbox.insert(
                tk.END,
                f"Layer {i + 1}: {layer['areal_density']} TFU ({elements_str})"
            )
        self.layer_listbox.select_set(self.selected_layer_index)
        self._restore_listbox_top_index(self.layer_listbox, top_index)

        # When starting the interface, filling in the textboxs:
        current_layer = self.target["layers"][self.selected_layer_index]
        self.AD_entry.delete(0, tk.END)
        self.AD_entry.insert(0,str(current_layer["areal_density"])) 

    def refresh_element_list(self)->None:
        if self.selected_el_index >= len(self.target["layers"][self.selected_layer_index]["elements"]):
            self.selected_el_index = max(0, len(self.target["layers"][self.selected_layer_index]["elements"]) - 1)
        top_index = self._get_listbox_top_index(self.elem_listbox)
        self.elem_listbox.delete(0, tk.END)
        current_layer = self.target["layers"][self.selected_layer_index]
        for el in current_layer["elements"]:
            self.elem_listbox.insert(
                tk.END,
                f"{periodictable.elements[el['Z']].symbol} (Z={el['Z']}), {el['percent_at']:.2f} % at."
                )
        self.elem_listbox.select_set(self.selected_el_index)
        self._restore_listbox_top_index(self.elem_listbox, top_index)

        # When starting the interface, filling in the textboxs:
        element = current_layer["elements"][self.selected_el_index]
        self.element_Z_entry.delete(0, tk.END)
        self.element_Z_entry.insert(0, str(element["Z"])) 
        self.composition_percent_entry.delete(0, tk.END)
        self.composition_percent_entry.insert(0, str(element["percent_at"]))

    def refresh_Std_list(self)->None:
        if self.selected_Std_index >= len(self.std_target["layers"][0]["elements"]):
            self.selected_Std_index = max(0, len(self.std_target["layers"][0]["elements"]) - 1)
        top_index = self._get_listbox_top_index(self.Std_elem_listbox)
        self.Std_elem_listbox.delete(0, tk.END)
        current_layer = self.std_target["layers"][0]
        # Disabled Tk widgets must be temporarily enabled to update their contents.
        self.Std_layer_listbox.configure(state="normal")
        self.Std_layer_listbox.delete(0, tk.END)
        data = sorted(current_layer["elements"], key=lambda el: el["percent_at"], reverse=True)
        elements_str = ', '.join(
            f"{periodictable.elements[el['Z']].symbol}{round(el['percent_at'])}" for el in data
        )
        self.Std_layer_listbox.insert(
            tk.END, f"Layer 1: {current_layer['areal_density']} TFU ({elements_str})"
        )
        self.Std_layer_listbox.configure(state="disabled")
        self.Std_AD_entry.state(["!disabled"])
        self.Std_AD_entry.delete(0, tk.END)
        self.Std_AD_entry.insert(0, str(current_layer["areal_density"]))
        self.Std_AD_entry.state(["disabled"])
        for el in current_layer["elements"]:
            self.Std_elem_listbox.insert(
                tk.END,
                f"{periodictable.elements[el['Z']].symbol} (Z={el['Z']}), {el['percent_at']:.2f} % at."
                )
        self.Std_elem_listbox.select_set(self.selected_Std_index)
        self._restore_listbox_top_index(self.Std_elem_listbox, top_index)

        # When starting the interface, filling in the textboxs:
        element = current_layer["elements"][self.selected_Std_index]
        self.Std_element_Z_entry.delete(0, tk.END)
        self.Std_element_Z_entry.insert(0, str(element["Z"])) 
        self.Std_composition_percent_entry.delete(0, tk.END)
        self.Std_composition_percent_entry.insert(0, str(element["percent_at"]))

    # -------------------------------------------
    # Target Config Commands
    def on_add_layer_click(self)->None:
        self.target.add_layer()
        self.selected_layer_index = len(self.target["layers"]) - 1
        self.selected_el_index = 0
        self.refresh_layer_list()
        self.layer_listbox.see(self.selected_layer_index)
        self.refresh_element_list()

    def on_remove_layer_click(self)->None:
        self.target.remove_layer(self.selected_layer_index)
        self.selected_layer_index = max(0, self.selected_layer_index - 1)
        self.selected_el_index = 0
        self.refresh_layer_list()
        self.refresh_element_list()

    def on_duplicate_layer_click(self)->None:
        self.target.duplicate_layer(self.selected_layer_index)
        self.selected_layer_index = self.selected_layer_index + 1
        self.refresh_layer_list()
        self.refresh_element_list()

    def on_move_layer_up_click(self)->None:
        self.target.move_layer_up(self.selected_layer_index)
        self.selected_layer_index -= 1 if self.selected_layer_index > 0 else 0
        self.refresh_layer_list()
        self.refresh_element_list()

    def on_move_layer_down_click(self)->None:
        self.target.move_layer_down(self.selected_layer_index)
        self.selected_layer_index += 1 if self.selected_layer_index < len(self.target["layers"]) - 1 else 0
        self.refresh_layer_list()
        self.refresh_element_list()


    def on_add_element_click(self, target_type: Literal['target', 'std'] = 'target')->None:
        try:
            if target_type == 'target':
                self.target["layers"][self.selected_layer_index].add_element()
                self.selected_el_index = len(self.target["layers"][self.selected_layer_index]["elements"]) - 1
                self.refresh_element_list()
                self.elem_listbox.see(self.selected_el_index)
                self.refresh_layer_list()
            elif target_type == 'std':
                self.std_target["layers"][0].add_element()
                self.selected_Std_index = len(self.std_target["layers"][0]["elements"]) - 1
                self.refresh_Std_list()
                self.Std_elem_listbox.see(self.selected_Std_index)
        except ValueError:
            pass 

    def on_remove_element_click(self, target_type: Literal['target', 'std'] = 'target')->None:
        if target_type == 'target':
            self.target["layers"][self.selected_layer_index].remove_element(self.selected_el_index)
            self.selected_el_index = max(0, self.selected_el_index - 1)
            self.refresh_element_list()
            self.refresh_layer_list()
        elif target_type == 'std':
            self.std_target["layers"][0].remove_element(self.selected_Std_index)
            self.selected_Std_index = max(0, self.selected_Std_index - 1)
            self.refresh_Std_list()                

    def on_lock_and_normalize_click(self, target_type: Literal['target', 'std'] = 'target')->None:
        if target_type=='target':
            current_layer = self.target["layers"][self.selected_layer_index]
            index = self.selected_el_index
        elif target_type=='std':
            current_layer = self.std_target["layers"][0]
            index = self.selected_Std_index
        current_layer.lock_and_normalize(index)

        if target_type=='target':
            self.refresh_element_list()
            self.refresh_layer_list()
        elif target_type=='std':
            self.refresh_Std_list()

    # -------------------------------------------
    ## Selection handlers
    def on_layer_select(self, event=None)->None:
        """
        Updates the layer text entries when selecting a layer in the listbox
        """
        selected_layer_index = self.layer_listbox.curselection()
        if not selected_layer_index:
            return
        selected_layer_index = selected_layer_index[0]
        self.selected_layer_index = selected_layer_index
        current_layer = self.target["layers"][selected_layer_index]
        if self.selected_el_index >= len(current_layer["elements"]):
            self.selected_el_index = max(0, len(current_layer["elements"]) - 1)
        # Display the selected layer's thickness in the entry
        self.AD_entry.delete(0, tk.END)
        self.AD_entry.insert(0, str(current_layer["areal_density"]))

        self.refresh_layer_list()
        self.refresh_element_list()

    def on_layer_entry_update(self, event=None)->None:
        """
        Updates the layer listbox when values in the text entries are modified
        """
        selected = self.layer_listbox.curselection()
        if not selected:
            return
        try:
            new_AD = float(self.AD_entry.get())
            if new_AD > 0 :
                current_layer = self.target["layers"][self.selected_layer_index]
                current_layer["areal_density"] = new_AD
                self.refresh_layer_list()
            else:
                print("Value must be positive and non-zero.")
        except ValueError:
            print("Invalid input for areal density.")

    def on_element_select(self, event)->None:
        """
        Updates the element text entries when selecting an element in the listbox
        """
        selected_el_index = self.elem_listbox.curselection()
        if not selected_el_index:
            return
        selected_el_index = selected_el_index[0]
        self.selected_el_index = selected_el_index
        current_layer = self.target["layers"][self.selected_layer_index]
        element = current_layer["elements"][selected_el_index]

        self.element_Z_entry.delete(0, tk.END)
        self.element_Z_entry.insert(0, str(element["Z"]))
        self.composition_percent_entry.delete(0, tk.END)
        self.composition_percent_entry.insert(0, str(element["percent_at"]))
        self.refresh_layer_list()
        self.refresh_element_list()

    def on_element_entry_update(self, event=None, entry_type:Literal['Z', 'percent_at']=None)->None:
        """
        Updates the element listbox when values in the text entries are modified
        """
        selected = self.elem_listbox.curselection()  # Get selected element in the list
        if not selected:
            return
        current_layer = self.target["layers"][self.selected_layer_index]
        element = current_layer["elements"][self.selected_el_index]  
        try:
            if entry_type == 'Z':
                new_value = int(self.element_Z_entry.get())
                if 0 < new_value < 119:  # Make sure the element exist
                    element["Z"] = new_value  
            elif entry_type == 'percent_at':
                new_value = float(self.composition_percent_entry.get()) 
                if 0 <= new_value <= 100:  
                    element["percent_at"] = new_value  
            else:
                print("Unknown entry type")
            self.refresh_element_list()
            self.refresh_layer_list()
        except ValueError:
            print("Invalid input. Please enter a valid number.")

    def on_std_element_select(self, event)->None:
        """
        Updates the standard text entries when selecting an element in the listbox
        """
        selected = self.Std_elem_listbox.curselection()
        if not selected:
            return
        selected = selected[0]
        self.selected_Std_index = selected
        current_layer = self.std_target["layers"][0]
        element = current_layer["elements"][selected]

        self.Std_element_Z_entry.delete(0, tk.END)
        self.Std_element_Z_entry.insert(0, str(element["Z"]))
        self.Std_composition_percent_entry.delete(0, tk.END)
        self.Std_composition_percent_entry.insert(0, str(element["percent_at"]))
        self.refresh_Std_list()

    def on_std_element_entry_update(self, event=None, entry_type:Literal['Z', 'percent_at']=None)->None:
        """
        Updates the standard listbox when one of the text entry is changed
        """
        selected = self.Std_elem_listbox.curselection()  # Get Std selected element in the list
        if not selected:
            return

        current_layer = self.std_target["layers"][0]
        element = current_layer["elements"][self.selected_Std_index]  

        try:
            if entry_type == 'Z':
                new_value = int(self.Std_element_Z_entry.get())  
                if 0 < new_value < 119:  # Make sure the element exist
                    element["Z"] = new_value  
            elif entry_type == 'percent_at':
                new_value = float(self.Std_composition_percent_entry.get()) 
                if 0 <= new_value <= 100:  
                    element["percent_at"] = new_value  
            else:
                print("Unknown entry type")

            self.refresh_Std_list()

        except ValueError:
            print("Invalid input. Please enter a valid number.")

    # -------------------------------------------  
    def load_curve(self) -> None:
        file_path = filedialog.askopenfilename(
            title="Load Excitation Curve",
            filetypes=[
                ("Curve Files", "*.xlsx *.xls *.csv *.txt"),
                ("Excel Files", "*.xlsx *.xls"),
                ("Plain Text Files", "*.csv *.txt"),
                ("All Files", "*.*"),
            ],
        )
        if not file_path:
            return

        try:
            with open(self.settings_path, encoding="utf-8") as settings:
                columns = json.load(settings)["import_curve"]["columns"]
            tables = read_curve_tables(file_path, columns)
            if len(tables) == 1 and tables[0].mapping is not None:
                table = tables[0]
                curve = validate_curve(table, table.mapping)
            else:
                curve = CurveImportDialog(self, tables, file_path).show()
        except PermissionError as error:
            messagebox.showerror(
                "Permission Denied",
                f"Cannot open {error.filename or file_path}. If the file is open in another program, close it and try again.",
            )
            return
        except (OSError, ValueError, KeyError) as error:
            messagebox.showerror("Loading Error", f"Failed to load the data.\n{error}")
            return

        if curve is not None:
            self.exp_energy = curve.energies
            self.ec_yield = curve.yields
            self.ec_yErr = curve.uncertainties
            self.rescale_excitation_curve()

    def load_std(self)->None:
        file_path = filedialog.askopenfilename(title="Load Standard", filetypes=[("JSON files", "*.json")])
        if not file_path:
            return
        try:
            with open(file_path, 'r') as f:
                data = json.load(f)

            layers = [Layer(data=layer) for layer in data["layers"]]

            if len(layers) > 1:
                index = self.ask_layer(layers)
                if index is None:
                    return
                selected_layer = layers[index]
            else:
                selected_layer = layers[0]

            self.std_target["layers"] = [selected_layer]
            self.std_target["layers"][0]["areal_density"] = STANDARD_AREAL_DENSITY

            stopping_model = self._get_stopping_model()
            if stopping_model == "SRIM" and not calc_stopping.check_srim_path(self.settings_path):
                messagebox.showerror("Loading standard failed", "SRIM path not found.\n\nPlease check your settings.")
                return
            with open(self.settings_path, encoding="utf-8") as file:
                settings = json.load(file)
            self.std_target["layers"][0]["stopping"] = calc_stopping.calc_stopping_cross_section(
                self.std_target["layers"][0], 6385, stopping_model,
                **projectile_arguments(settings["reaction"], settings["SRIM_path"]),
            )

            # Check for the element of interest
            percent_at = self.std_target["layers"][0].find_element(self.Z2)
            if percent_at is None or percent_at == 0:
                messagebox.showerror("Calculation failed", f"Standard calculation error.\n\nNo {periodictable.elements[self.Z2].name.capitalize()} in the standard.")
                return

            print('Standard loaded')
            self.refresh_Std_list()
            self.TargetStd_notebook.select(self.Std_frame)  # Switch to the relevent tab

        except (OSError, KeyError, TypeError, ValueError) as e:
            messagebox.showerror("Loading Error", f"Couldn't load the standard or calculate its stopping cross section.\n\n{e}")

    def ask_layer(self, layers:list)->int:
        """"
        If multiple layers are found in the loaded standard, ask the user which one to keep.
        """
        popup = tk.Toplevel()
        popup.transient(self)
        popup.grab_set()
        popup.title("Select Layer")

        ttk.Label(popup, text="Multiple layers found. A standard should have a uniform composition and thus only one layer.\n\nSelect which layer to keep:", wraplength=300).pack(pady=5)

        def layer_label(i, layer):
            elements = sorted(layer.get("elements", []), key=lambda e: e.get("percent_at", 0), reverse=True)
            elements_str = ', '.join(f"{periodictable.elements[el['Z']].symbol}{int(el['percent_at'])}" for el in elements)
            return f"Layer {i+1}: {layer['areal_density']} TFU ({elements_str})"

        options = [layer_label(i, layer) for i, layer in enumerate(layers)]
        selected = tk.StringVar(value=options[0])
        dropdown = ttk.Combobox(popup, textvariable=selected, values=options, state="readonly", width=50)
        dropdown.pack(pady=5)

        result = [None]

        def confirm():
            result[0] = options.index(selected.get())
            popup.destroy()

        ttk.Button(popup, text="Confirm", command=confirm).pack(pady=5)

        # Centering the popup on main window
        popup.withdraw()
        popup.update_idletasks()
        x = self.winfo_x() + (self.winfo_width() // 2) - (popup.winfo_width() // 2)
        y = self.winfo_y() + (self.winfo_height() // 2) - (popup.winfo_height() // 2)
        popup.geometry(f"400x150+{x}+{y}")
        popup.deiconify()

        popup.wait_window()
        return result[0]

    # ----
    def load_target(self)->None:
        file_path = filedialog.askopenfilename(title="Load Target", filetypes=[("JSON files", "*.json")])
        if not file_path:
            return
        try:
            with open(file_path,'r') as f:
                data = json.load(f)
            self.target["layers"] = [Layer(data=layer) for layer in data["layers"]]
            print('Target loaded')
        except ValueError:
            print("Couldn't load the data.")
        self.refresh_layer_list()
        self.refresh_element_list()
        self.TargetStd_notebook.select(self.target_frame)  # Switch to the relevent tab

    def save_simulation(self)->None:
        file_path = filedialog.asksaveasfilename(
            defaultextension=".json",
            filetypes=[("JSON files", "*.json")],
            title="Save Simulation"
        )
        if not file_path:
            return

        try:
            with open(self.settings_path, encoding="utf-8") as file:
                settings = json.load(file)
            save_simulation(file_path, self._simulation_document(settings))
        except (OSError, KeyError, TypeError, ValueError) as e:
            messagebox.showerror("Save Simulation", f"Couldn't save the simulation.\n\n{e}")
            return
        print(f"Simulation saved to: {file_path}")

    def _simulation_document(self, settings: dict) -> dict:
        reaction = {key: settings["reaction"][key] for key in ("Z1", "A1", "Z2", "A2")}
        resonance = {key: settings["resonance"][key] for key in ("E_R", "Gamma", "Sigma")}
        resonance["Off-resonance"] = settings["resonance"].get("Off-resonance", 0.0)
        for key in ("input_mode", "strength"):
            if key in settings["resonance"]:
                resonance[key] = settings["resonance"][key]
        manual_k = self.manual_k_entry.get()
        if manual_k == self._manual_k_display_value and self._manual_k_original_value is not None:
            manual_k = self._manual_k_original_value
        document = {
            "format": "HyProC simulation",
            "version": 1,
            "saved_at": datetime.now().isoformat(timespec="seconds"),
            "reaction": reaction,
            "resonance": resonance,
            "target": self.target,
            "standard": self.std_target,
            "experimental_curve": {
                "energy": getattr(self, "exp_energy", []),
                "yield": getattr(self, "ec_yield", []),
                "yield_error": getattr(self, "ec_yErr", []),
            },
            "simulated_curve": {
                "energy": getattr(self, "sim_energy", []),
                "yield": getattr(self, "sim_curve", []),
            },
            "chi_squared": self.chi_val,
            "chi_squared_energy_bounds": self.chi_energy_bounds_history,
            "target_history": self.target_history,
            "chi_squared_start": self.start_ctr,
            "options": {
                "standard_yield": self.std_Yield_entry.get(),
                "manual_k_factor": manual_k,
                "standard_charge_state": self.standard_charge_entry.get(),
                "target_charge_state": self.target_charge_entry.get(),
                "target_temperature": self.target_temperature_entry.get(),
                "standard_temperature": self.standard_temperature_entry.get(),
                "beam_width": self.beamSD_entry.get(),
                "offset": self.offset_entry.get(),
                "stopping_model": self.stopping_model_combobox.get(),
                "straggling_model": self.straggling_model_combobox.get(),
                "doppler": self.Doppler_bool.get(),
                "save_broadening_data": self.broadSave_bool.get(),
                "autoscale": self.autoscale_exc_bool.get(),
                "sim_markers": self.sim_markers_bool.get(),
                "show_chi_energy_bounds": self.show_chi_energy_bounds_bool.get(),
                "chi_energy_min": self.chi_energy_min_entry.get(),
                "chi_energy_max": self.chi_energy_max_entry.get(),
            },
            "energy_range": {
                "minimum": getattr(self, "e_min", None),
                "maximum": getattr(self, "e_max", None),
                "step_size": getattr(self, "energy_step_size", 1.0),
            },
        }
        # Retain unknown fields from a loaded simulation, including nested extensions.
        def merge(existing, current):
            for key, value in current.items():
                if isinstance(value, dict) and isinstance(existing.get(key), dict):
                    merge(existing[key], value)
                else:
                    existing[key] = value
            return existing
        result = merge(copy.deepcopy(getattr(self, "_loaded_simulation", {})), document)
        result["options"].pop("track_target_changes", None)  # Obsolete setting.
        return result

    def load_simulation(self)->None:
        file_path = filedialog.askopenfilename(
            title="Load Simulation",
            filetypes=[("JSON files", "*.json")]
        )
        if not file_path:
            return

        try:
            data = load_simulation(file_path)
            target = make_target(data["target"])
            standard = make_target(data["standard"])

            experimental_curve = data["experimental_curve"]
            exp_energy = experimental_curve["energy"]
            ec_yield = experimental_curve["yield"]
            ec_y_error = experimental_curve["yield_error"]
            if not all(isinstance(values, list) for values in (exp_energy, ec_yield, ec_y_error)):
                raise ValueError("Experimental curve data must be stored as lists.")
            if bool(ec_yield) != bool(ec_y_error) or (
                ec_yield and not (len(exp_energy) == len(ec_yield) == len(ec_y_error))
            ):
                raise ValueError("Experimental curve arrays must have equal lengths.")
            if not all(isinstance(value, (int, float)) for values in (exp_energy, ec_yield, ec_y_error) for value in values):
                raise ValueError("Experimental curve values must be numeric.")

            simulated_curve = data["simulated_curve"]
            sim_energy = simulated_curve["energy"]
            sim_curve = simulated_curve["yield"]
            if not isinstance(sim_energy, list) or not isinstance(sim_curve, list):
                raise ValueError("Simulated curve data must be stored as lists.")
            if len(sim_energy) != len(sim_curve):
                raise ValueError("Simulated curve arrays must have equal lengths.")
            if not all(isinstance(value, (int, float)) for values in (sim_energy, sim_curve) for value in values):
                raise ValueError("Simulated curve values must be numeric.")

            chi_values = data["chi_squared"]
            if not isinstance(chi_values, list):
                raise ValueError("Chi-squared history must be stored as a list.")
            if not all(isinstance(value, (int, float)) for value in chi_values):
                raise ValueError("Chi-squared values must be numeric.")
            target_history = data.get("target_history", data.get("chi_squared_targets"))
            if target_history is None:
                target_history = [None] * len(chi_values)
            if not isinstance(target_history, list) or len(target_history) != len(chi_values):
                raise ValueError("Chi-squared target history must match the chi-squared history length.")
            target_history = [make_target(item) if item is not None else None for item in target_history]
            chi_bounds_history = data.get("chi_squared_energy_bounds")
            if chi_bounds_history is None:
                chi_bounds_history = [None] * len(chi_values)
            if not isinstance(chi_bounds_history, list) or len(chi_bounds_history) != len(chi_values):
                raise ValueError("Chi-squared energy bounds history must match the chi-squared history length.")
            for bounds in chi_bounds_history:
                if bounds is None:
                    continue
                if not isinstance(bounds, list) or len(bounds) != 2:
                    raise ValueError("Each chi-squared energy bound entry must contain a minimum and maximum.")
                if any(value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)) or not np.isfinite(value)) for value in bounds):
                    raise ValueError("Chi-squared energy bounds must be finite numbers or null.")
                if bounds[0] is not None and bounds[1] is not None and bounds[0] > bounds[1]:
                    raise ValueError("A saved chi-squared minimum energy is greater than its maximum.")
            chi_bounds_history = [
                None if bounds is None else (bounds[0], bounds[1])
                for bounds in chi_bounds_history
            ]
            options = data["options"]
            energy_range = data["energy_range"]
            if not isinstance(options, dict) or not isinstance(energy_range, dict):
                raise ValueError("Simulation options and energy range must be JSON objects.")
            if not all(key in energy_range for key in ("minimum", "maximum")):
                raise ValueError("Saved energy range is incomplete.")
            if energy_range["minimum"] is not None and not isinstance(energy_range["minimum"], (int, float)):
                raise ValueError("Minimum energy must be numeric or null.")
            if energy_range["maximum"] is not None and not isinstance(energy_range["maximum"], (int, float)):
                raise ValueError("Maximum energy must be numeric or null.")
            step_size = energy_range.get("step_size")
            if step_size is None and isinstance(energy_range.get("points"), int):
                point_count = energy_range["points"]
                minimum = energy_range["minimum"]
                maximum = energy_range["maximum"]
                if minimum is not None and maximum is not None and point_count > 1:
                    step_size = (maximum - minimum) / (point_count - 1)
                else:
                    step_size = 1.0
            if (
                isinstance(step_size, bool)
                or not isinstance(step_size, (int, float))
                or not np.isfinite(step_size)
                or step_size <= 0
            ):
                raise ValueError("Energy range step size must be a finite positive number.")
            if not all(isinstance(options[key], str) for key in ("standard_yield", "beam_width", "offset", "straggling_model")):
                raise ValueError("Saved calculation input values must be strings.")
            manual_k_factor = options.get("manual_k_factor", "")
            if not isinstance(manual_k_factor, str):
                raise ValueError("Saved manual K factor must be a string.")
            target_temperature = options.get("target_temperature", "20")
            standard_temperature = options.get("standard_temperature", "20")
            validate_temperature(target_temperature, "Target")
            validate_temperature(standard_temperature, "Standard")
            if not all(isinstance(options[key], bool) for key in ("doppler", "save_broadening_data")):
                raise ValueError("Saved calculation flags must be boolean values.")
            autoscale = options.get("autoscale", True)
            if not isinstance(autoscale, bool):
                raise ValueError("Saved autoscale setting must be a boolean value.")
            sim_markers = options.get("sim_markers", True)
            if not isinstance(sim_markers, bool):
                raise ValueError("Saved simulated curve markers setting must be a boolean value.")
            show_chi_energy_bounds = options.get("show_chi_energy_bounds", True)
            if not isinstance(show_chi_energy_bounds, bool):
                raise ValueError("Saved chi-squared energy bounds visibility setting must be a boolean value.")
            chi_energy_min = options.get("chi_energy_min", "")
            chi_energy_max = options.get("chi_energy_max", "")
            if not isinstance(chi_energy_min, str) or not isinstance(chi_energy_max, str):
                raise ValueError("Saved chi-squared energy bounds must be strings.")
            for value in (chi_energy_min, chi_energy_max):
                if value.strip():
                    if not np.isfinite(float(value)):
                        raise ValueError("Saved chi-squared energy bounds must be finite numbers.")
            if chi_energy_min.strip() and chi_energy_max.strip() and float(chi_energy_min) > float(chi_energy_max):
                raise ValueError("Saved chi-squared minimum energy is greater than its maximum.")
            if options["straggling_model"] not in STRAGGLING_MODELS:
                raise ValueError("The saved straggling model is not supported.")
            stopping_model = options.get("stopping_model")
            if stopping_model not in self.stopping_model_combobox["values"]:
                stopping_model = "SRIM"
            chi_start = data.get("chi_squared_start", 0)
            if not isinstance(chi_start, int):
                raise ValueError("Chi-squared history position must be an integer.")
            reaction = data.get("reaction")
            resonance = data.get("resonance")
            if (reaction is None) != (resonance is None):
                raise ValueError("Saved reaction and resonance settings must both be present.")
            if reaction is not None:
                reaction, resonance = validate_physics(reaction, resonance)
            legacy_charges = "standard_charge_state" not in options or "target_charge_state" not in options
            standard_charge = options.get("standard_charge_state", "")
            target_charge = options.get("target_charge_state", "")
            if not isinstance(standard_charge, str) or not isinstance(target_charge, str):
                raise ValueError("Saved charge states must be strings.")
            if standard_charge.strip():
                charge_state(standard_charge, "Standard")
            if target_charge.strip():
                charge_state(target_charge, "Target")
        except (OSError, json.JSONDecodeError, AttributeError, KeyError, TypeError, ValueError) as e:
            messagebox.showerror("Load Simulation", f"Couldn't load the simulation.\n\n{e}")
            return

        if legacy_charges:
            answer = ChargeStateDialog(self, title="Charge states for older simulation").result
            if answer is None:
                return
            standard_charge, target_charge = answer
            manual_k_factor = ""

        if reaction is not None:
            try:
                with open(self.settings_path, "r", encoding="utf-8") as file:
                    current_settings = json.load(file)
                current_settings["reaction"].update(reaction)
                current_settings["resonance"].update(resonance)
                with open(self.settings_path, "w", encoding="utf-8") as file:
                    json.dump(current_settings, file, indent=4)
                self.reload_reaction_settings()
            except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as e:
                messagebox.showerror(
                    "Load Simulation",
                    f"Couldn't apply the simulation's reaction settings.\n\n{e}",
                )
                return

        self.target = target
        self._loaded_simulation = copy.deepcopy(data)
        self.std_target = standard
        self.exp_energy = exp_energy
        self.ec_yield = ec_yield
        self.ec_yErr = ec_y_error
        self.sim_energy = sim_energy
        self.sim_curve = sim_curve
        self.chi_val = chi_values
        self.chi_energy_bounds_history = chi_bounds_history
        self.target_history = target_history
        self.start_ctr = max(0, min(chi_start, max(0, len(self.chi_val) - self.visible_count)))
        self.selected_layer_index = 0
        self.selected_el_index = 0
        self.selected_Std_index = 0

        self.std_Yield_entry.delete(0, tk.END)
        self.std_Yield_entry.insert(0, options["standard_yield"])
        self.standard_charge_entry.state(["!disabled"])
        self.standard_charge_entry.delete(0, tk.END)
        self.standard_charge_entry.insert(0, standard_charge)
        self.target_charge_entry.delete(0, tk.END)
        self.target_charge_entry.insert(0, target_charge)
        self._manual_k_original_value = None
        self._manual_k_display_value = None
        self.manual_k_entry.delete(0, tk.END)
        self.manual_k_entry.insert(0, manual_k_factor)
        self.standard_temperature_entry.state(["!disabled"])
        self.standard_temperature_entry.delete(0, tk.END)
        self.standard_temperature_entry.insert(0, str(standard_temperature))
        self.on_manual_k_change()
        self.target_temperature_entry.delete(0, tk.END)
        self.target_temperature_entry.insert(0, str(target_temperature))
        self.beamSD_entry.delete(0, tk.END)
        self.beamSD_entry.insert(0, options["beam_width"])
        self.offset_entry.delete(0, tk.END)
        self.offset_entry.insert(0, options["offset"])
        self.stopping_model_combobox.set(stopping_model)
        straggling_model = options["straggling_model"]
        if straggling_model not in self.straggling_model_combobox["values"]:
            straggling_model = "Bohr"
        self.straggling_model_combobox.set(straggling_model)
        self.Doppler_bool.set(options["doppler"])
        self.broadSave_bool.set(options["save_broadening_data"])
        self.autoscale_exc_bool.set(autoscale)
        self.sim_markers_bool.set(sim_markers)
        self.show_chi_energy_bounds_bool.set(show_chi_energy_bounds)
        self.chi_energy_min_entry.delete(0, tk.END)
        self.chi_energy_min_entry.insert(0, chi_energy_min)
        self.chi_energy_max_entry.delete(0, tk.END)
        self.chi_energy_max_entry.insert(0, chi_energy_max)

        self.e_min = energy_range["minimum"]
        self.e_max = energy_range["maximum"]
        self.energy_step_size = step_size
        self.refresh_layer_list()
        self.refresh_element_list()
        self.refresh_Std_list()
        self.rescale_excitation_curve()
        self.update_chi_plot()
        self.TargetStd_notebook.select(self.target_frame)
        print(f"Simulation loaded from: {file_path}")

    def generate_exp_from_sim(self)->None:
        sim_energy = getattr(self, "sim_energy", [])
        sim_curve = getattr(self, "sim_curve", [])
        if not sim_energy or not sim_curve:
            messagebox.showerror("Generate curve","No simulation curve data to load as experimental curve.")
            return
        if len(sim_energy) != len(sim_curve):
            messagebox.showerror("Generate curve", "The simulated energy and yield data do not have matching lengths.")
            return
        self.exp_energy = sim_energy.copy()
        self.ec_yield = sim_curve.copy()
        self.ec_yErr = [0.0] * len(self.exp_energy)
        self.update_exc_plot(preserve_view=False)
    
    def on_remove_exp(self)->None:
        x_limits = self.ax0.get_xlim()
        y_limits = self.ax0.get_ylim()
        self.ec_yield = []
        self.ec_yErr = []
        self.exp_energy = []
        self.update_exc_plot(preserve_view=False)
        self.ax0.set_xlim(x_limits)
        self.ax0.set_ylim(y_limits)
        self.canvas.draw()

    def on_remove_sim(self)->None:
        x_limits = self.ax0.get_xlim()
        y_limits = self.ax0.get_ylim()
        self.sim_curve = []
        self.sim_energy = []
        self.update_exc_plot(preserve_view=False)
        self.ax0.set_xlim(x_limits)
        self.ax0.set_ylim(y_limits)
        self.canvas.draw()

    def reset_chi_history(self)->None:
        self.chi_val = []
        self.chi_energy_bounds_history = []
        self.target_history = []
        self.start_ctr = 0
        self.update_chi_plot()

    # ----
    def open_settings(self):
        dialog = SettingsDialog(self, self.settings_path)
        dialog.show()

    def open_reaction_settings(self)->None:
        ReactionDialog(self, self.settings_path)

    def reload_reaction_settings(self)->None:
        with open(self.settings_path, "r", encoding="utf-8") as file:
            settings = json.load(file)
        reaction = settings["reaction"]
        self.Z2 = int(reaction["Z2"])
        is_nitrogen_15 = (int(reaction["Z1"]), int(reaction["A1"])) == (7, 15)
        models = STRAGGLING_MODELS if is_nitrogen_15 else ("None", "Bohr")
        self.straggling_model_combobox.configure(values=models)
        if self.straggling_model_combobox.get() not in models:
            self.straggling_model_combobox.set("Bohr")

    def open_manual(self):
        manual_path = find_resource("manual/HyProC_Manual.pdf")
        if manual_path is None:
            messagebox.showerror("Manual not found", "Could not find the HyProC user manual.")
            return
        if sys.platform == "win32":
            os.startfile(manual_path)
        elif sys.platform == "darwin":
            subprocess.run(["open", manual_path])
        else:
            subprocess.run(["xdg-open", manual_path])

    # -------------------------------------------
    def ask_energy_range(self, offset: float = 0.0) -> tuple[float, float, float] | tuple[float, float, int, list[float]] | None:
        try:
            offset = float(self.offset_entry.get())
        except ValueError:
            offset = 0.0

        dialog = EnergyRangeDialog(
            self,
            offset=offset,
            e_min=getattr(self, "e_min", None),
            e_max=getattr(self, "e_max", None),
            step_size=getattr(self, "energy_step_size", 2.5),
            sim_energy=getattr(self, "sim_energy", None),
        )
        return dialog.show()

    # -------------------------------------------
    def start_calc(self, mode:Literal["normal","custom", "loaded_curve"]="normal")->None:
        """
        Prevents the GUI from freezing under load.

        Parameters
        ----------
        mode : Literal["normal", "custom", "loaded_curve"]
            Normal reuses current simulated energies, then loaded curve energies, or asks for a range if neither exists. Custom always asks for a new range. Loaded_curve uses the loaded curve energies.
        """
        if mode == "normal":
            threading.Thread(target=self.Calculation).start() 
        elif mode == "custom":
            threading.Thread(target=lambda: self.Calculation(force_energy_range=True)).start()
        elif mode == "loaded_curve":
            threading.Thread(target=lambda: self.Calculation(use_loaded_curve_energies=True)).start()

    def _get_stopping_model(self)->Literal["SRIM", "SCS-25-Solid"]:
        if self.stopping_model_combobox.get() == "SCS-25-Solid":
            return "SCS-25-Solid"
        return "SRIM"

    def Calculation(self, force_energy_range: bool = False, use_loaded_curve_energies: bool = False)->None:
        """Generate and display an excitation curve using the shared engine."""
        try:
            with open(self.settings_path, encoding="utf-8") as file:
                settings = json.load(file)
            document = self._simulation_document(settings)
            options = document["options"]
            validate_temperature(options["target_temperature"], "Target")
            if not options["manual_k_factor"].strip():
                validate_temperature(options["standard_temperature"], "Standard")
            options["stopping_model"] = self._get_stopping_model()
            try:
                offset = float(options["offset"])
            except ValueError:
                offset = 0.0
            options["offset"] = str(offset)
            bounds = self.get_chi_energy_bounds()
            if bounds is None:
                return
            if options["stopping_model"] == "SRIM" and not calc_stopping.check_srim_path(self.settings_path):
                raise ValueError("SRIM path not found. Please check your settings.")
            save_broadening = options["save_broadening_data"]
            if save_broadening:
                save_root = settings.get("save_path", "")
                if not save_root.strip() or not os.path.isdir(save_root):
                    raise ValueError("Please configure a valid data save folder in Settings.")

            energies = getattr(self, "sim_energy", None) or getattr(self, "exp_energy", None)
            if use_loaded_curve_energies:
                energies = getattr(self, "exp_energy", None)
                if not energies:
                    raise ValueError("No loaded curve energies are available.")
            if force_energy_range or not energies:
                chosen = self.ask_energy_range(offset)
                if chosen is None:
                    return
                if len(chosen) == 4:
                    incident_energies = list(chosen[3])
                else:
                    self.e_min, self.e_max, self.energy_step_size = chosen
                    incident_energies = [energy - offset for energy in energy_values(*chosen)]
            else:
                incident_energies = [energy - offset for energy in energies]

            self.run_button.config(text="Working...", state="disabled")
            self.run_menu_button.config(state="disabled")
            calculation_start_time = time.perf_counter()
            print("*-*-*-*-*-*-* Starting Calculation *-*-*-*-*-*-*")
            document["target"] = make_target(self.target)
            target_snapshot = make_target(document["target"])
            self.target.normalize_all_layers()
            self.refresh_layer_list()
            self.refresh_element_list()
            if save_broadening:
                self.session_dir = str(Path(save_root, "HyProC", "Session " + self.timestamp))
                run_directory = Path(self.session_dir, f"Run {self.runNbr}")
                run_directory.mkdir(parents=True)

            def diagnostic_path(index, energy):
                path = run_directory / f"datapoint{index}"
                path.mkdir()
                (path / f"_E={energy:.1f}kev.dat").touch()
                return path

            result = _simulate(
                document,
                srim_path=settings["SRIM_path"],
                incident_energies=incident_energies,
                diagnostic_path=diagnostic_path if save_broadening else None,
            )
            if result.standard_stopping is not None:
                standard_layer = self.std_target["layers"][0]
                standard_layer["stopping"] = result.standard_stopping
                if standard_layer.normalize():
                    self.refresh_Std_list()
            print("K:", result.normalization_factor)
            self.sim_energy, self.sim_curve = result.energy, result.yield_values
            self.update_exc_plot(preserve_view=not self.autoscale_exc_bool.get())
            minimum, maximum = bounds
            selected = [
                (energy, value) for energy, value in zip(self.exp_energy or [], self.ec_yield or [])
                if (minimum is None or energy >= minimum) and (maximum is None or energy <= maximum)
            ]
            chi = calc_curve.chi_squared_test(
                [energy for energy, _ in selected], [value for _, value in selected],
                self.sim_energy, self.sim_curve,
            )
            self.chi_val.append(round(chi, 2))
            self.chi_energy_bounds_history.append(bounds)
            self.target_history.append(target_snapshot)
            if len(self.chi_val) > self.visible_count:
                self.scroll_down()
            self.update_chi_plot()
            self.runNbr += 1
            if save_broadening:
                print(f"Run data saved in: {run_directory}")
            print(f"Calculation took {time.perf_counter() - calculation_start_time:.2f} seconds.")
        except Exception as error:
            traceback.print_exc()
            messagebox.showerror("Calculation failed", str(error))
        finally:
            self.run_button.config(text="Run Calculation", style="Center.TButton", state="normal")
            self.run_menu_button.config(state="normal")

    def _close_Z2_profile(self)->None:
        self.Z2_profile.destroy()
        self.Z2_profile = None
    
    def plot_Z2_profile(self)->None:
        x,y = calc_curve.cH_make(self.target, self.Z2)

        # --- If the window already exists, bring it to the front ---
        if self.Z2_profile is not None and self.Z2_profile.winfo_exists():
            self.Z2_profile.lift()

        # --- Creating new window if it doesn't exist or was closed ---
        else:
            self.Z2_profile = tk.Toplevel(self)
            self.Z2_profile.title("Hydrogen Profile")
            fig = Figure(figsize=(8, 5))
            ax = fig.add_subplot()
            canvas_H = FigureCanvasTkAgg(fig, master=self.Z2_profile)
            canvas_H.draw()
            canvas_H.get_tk_widget().pack(fill="both", expand=True)

            toolbar = NavigationToolbar2Tk(canvas_H, self.Z2_profile)
            toolbar.update()
            toolbar.pack(fill='x')

            self.Z2_profile.fig = fig
            self.Z2_profile.ax = ax
            self.Z2_profile.canvas = canvas_H

            self.Z2_profile.update_idletasks()
            x_win = self.winfo_x() + (self.winfo_width() // 2) - (self.Z2_profile.winfo_width() // 2)
            y_win = self.winfo_y() + (self.winfo_height() // 2) - (self.Z2_profile.winfo_height() // 2)
            self.Z2_profile.geometry(f"800x600+{x_win}+{y_win}")

            self.Z2_profile.protocol("WM_DELETE_WINDOW",self._close_Z2_profile)

        # --- Updating the plot itself ---
        ax = self.Z2_profile.ax
        ax.clear()
        ax.step(x,y,where='pre',linewidth=2,color='tab:red')
        # plt.semilogy()
        ax.set_xlabel("x (TFU)", fontsize=16)
        ax.set_ylabel("H content (at. %)", fontsize=16)
        ax.set_xlim(left=0)
        ax.set_ylim(bottom=0.01)
        ax.set_ylim(top=max(y)+9)
        ax.grid()
        ax.grid(which='minor')
        highlight_ranges = list(zip(x[:-1], x[1:]))

        #labels = ['Matrice C', 'Matrice Ti','','','']
        #legend_patches = [Patch(facecolor=colors[i], alpha=0.999, label=labels[i]) 
        #    for i in range(len(highlight_ranges))]

        #ax = plt.gca()
        colors = ["#cfcfcf" if i % 2 == 0 else "#f0f0f0" for i, _ in enumerate(highlight_ranges)]

        # Changing the background of the graph
        for i, (start, end) in enumerate(highlight_ranges):
            ax.axvspan(start, end, color=colors[i % len(colors)], alpha=0.85)
            pass
        
        # Add text labels above each step
        disp_y_shift = 1*max(y)/100 if not max(y) == 0 else 0.05
        for i in range(1,len(x)-1):
            x_mid = (x[i-1] + x[i]) / 2       # midpoint of the horizontal segment
            y_pos = y[i]                
            ax.text(x_mid, y_pos+disp_y_shift, str(x[i]-x[max(i-1,0)])+" TFU", ha='center', va='bottom', fontsize=9)
            ax.text(x_mid, y_pos+5*disp_y_shift, f"{y[i]:.2f} %", ha='center', va='bottom', fontsize=12)

        # Adjust the last point: center relative to previous x
        x_last = (x[-2] + x[-1]) / 2  # midpoint between last two x
        y_last = y[-1]
        ax.text(x_last, y_last+disp_y_shift, str(x[-1]-x[-2])+" TFU", ha='center', va='bottom', fontsize=9)
        ax.text(x_last, y_last+5*disp_y_shift, f"{y_last:.2f} %", ha='center', va='bottom', fontsize=12)

        self.Z2_profile.canvas.draw_idle()

    def Autofit(self)->None:
        print("Not implemented yet")  

    def save_json(self, target_type: Literal['target', 'std'] = 'target', savepath: str | None = None) -> None:
        """
        Saves the current target or standard configuration as a JSON file.
        """
        file_path = savepath or filedialog.asksaveasfilename(
            defaultextension=".json",
            filetypes=[("JSON files", "*.json")],
            title="Save JSON File"
        )
        if file_path:
            with open(file_path, 'w') as file:
                json.dump(self.std_target if target_type == "std" else self.target, file, indent=4)
            print(f"File saved to: {file_path}")

    def save_sim_curve_txt(self)->None:
        """
        Saves the simulated excitation curve as a TXT file.
        """
        if not hasattr(self, "sim_curve"):
            messagebox.showwarning("Save simulated curve", "No simulated excitation curve to save")
            return
        file_path = filedialog.asksaveasfilename(
            defaultextension=".txt",
            filetypes=[("TXT file", "*.txt")],
            title="Save Simulated curve"
        )
        if not file_path:
            return
        try:
            with open(file_path, 'w') as file:
                for v1, v2 in zip(self.sim_energy, self.sim_curve):
                    file.write(f"{v1:.3f}\t{v2:.1f}\n")
            print(f"File saved to: {file_path}")
        except Exception as e:
            print(f"An error occurred: {type(e).__name__}: {e}")

    def on_close(self)->None:
        exitDialogResult = messagebox.askyesnocancel("Quit", "Save the simulation before closing?")
        if exitDialogResult is None:
            return
        if exitDialogResult:
            self.save_simulation()
        self.quit()

def main(*, settings_path: Path | None = None) -> None:
    app = GUI_App(settings_path=settings_path)
    app.mainloop()


if __name__ == "__main__":
    main()
