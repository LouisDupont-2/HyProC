"""Collect missing charge states when opening an older simulation."""

import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

from .simulation import charge_state


class ChargeStateDialog(simpledialog.Dialog):
    def body(self, master):
        ttk.Label(master, text="Enter the charge states used for this older simulation.").grid(row=0, column=0, columnspan=3, pady=8)
        ttk.Label(master, text="Standard").grid(row=1, column=1)
        ttk.Label(master, text="Target").grid(row=1, column=2)
        ttk.Label(master, text="Charge state (+)").grid(row=2, column=0, padx=8)
        self.standard = ttk.Entry(master, width=10)
        self.target = ttk.Entry(master, width=10)
        self.standard.grid(row=2, column=1, padx=5)
        self.target.grid(row=2, column=2, padx=5)
        ttk.Label(master, text="Any saved manual K will be cleared; enter a physical K if needed.").grid(row=3, column=0, columnspan=3, pady=8)
        return self.standard

    def validate(self):
        try:
            charge_state(self.standard.get(), "Standard")
            charge_state(self.target.get(), "Target")
        except ValueError as error:
            messagebox.showerror("Charge states", str(error), parent=self)
            return False
        return True

    def apply(self):
        self.result = (self.standard.get().strip(), self.target.get().strip())
