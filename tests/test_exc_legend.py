from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from hyproc.UI import GUI_App


class ExcitationLegendTest(unittest.TestCase):
    def setUp(self):
        figure = Figure()
        self.app = SimpleNamespace(
            figure0=figure, ax0=figure.subplots(), canvas=FigureCanvasAgg(figure),
            exp_energy=[1, 2], ec_yield=[2, 3], ec_yErr=[0.2, 0.3],
            sim_energy=[1, 2], sim_curve=[3, 4],
            sim_markers_bool=SimpleNamespace(get=lambda: False),
            show_chi_energy_bounds_bool=SimpleNamespace(get=lambda: False),
        )
        GUI_App.update_exc_plot(self.app)

    def click(self, label, x_offset=0):
        legend = self.app.ax0.get_legend()
        renderer = self.app.canvas.get_renderer()
        text = next(item for item in legend.get_texts() if item.get_text() == label)
        bbox = text.get_window_extent(renderer)
        legend_bbox = legend.get_window_extent(renderer)
        GUI_App.on_exc_legend_click(self.app, SimpleNamespace(
            button=1, x=legend_bbox.x0 + x_offset, y=(bbox.y0 + bbox.y1) / 2,
        ))

    def test_toggle_errorbars_and_persist_across_redraw(self):
        self.click('Exp', -2)
        self.assertTrue(all(not artist.get_visible() for artist in self.app._exc_curve_artists['Exp']))
        self.assertTrue(all(artist.get_visible() for artist in self.app._exc_curve_artists['Sim']))
        self.assertEqual(self.app.ax0.get_legend().get_texts()[0].get_alpha(), 0.25)
        GUI_App.update_exc_plot(self.app)
        self.assertTrue(all(not artist.get_visible() for artist in self.app._exc_curve_artists['Exp']))
        self.click('Exp')
        self.assertTrue(all(artist.get_visible() for artist in self.app._exc_curve_artists['Exp']))
        self.assertEqual(self.app.ax0.get_legend().get_texts()[0].get_alpha(), 1.0)

    def test_sim_and_outside_click(self):
        GUI_App.on_exc_legend_click(self.app, SimpleNamespace(button=1, x=0, y=0))
        self.assertTrue(self.app._exc_curve_artists['Sim'][0].get_visible())
        self.click('Sim')
        self.assertFalse(self.app._exc_curve_artists['Sim'][0].get_visible())


if __name__ == '__main__':
    unittest.main()
