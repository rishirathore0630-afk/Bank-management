"""
Bank Management System - Tkinter GUI
Data is stored in data.json (same file/format as your original program).
"""

import hashlib
import hmac
import json
import os
import random
import re
import string
import tkinter as tk
from tkinter import messagebox, ttk

DB_FILE = "data.json"
MAX_DEPOSIT = 10000


class BankError(Exception):
    """Raised for any validation / business-rule problem."""


# --------------------------------------------------------------------------
# Backend (no GUI code here)
# --------------------------------------------------------------------------
class Bank:
    def __init__(self, db_file=DB_FILE):
        self.db_file = db_file
        self.load_error = None
        self.data = self._load()

    # ---------- storage ----------
    def _load(self):
        if not os.path.exists(self.db_file):
            return []
        try:
            with open(self.db_file, "r") as fs:
                data = json.load(fs)
            if not isinstance(data, list):
                raise ValueError("data file must contain a list")
            return data
        except (OSError, ValueError) as err:
            # Keep the unreadable file as a backup so it is never overwritten
            self.load_error = f"Could not read {self.db_file}: {err}"
            try:
                os.replace(self.db_file, self.db_file + ".bak")
            except OSError:
                pass
            return []

    def _save(self):
        tmp = self.db_file + ".tmp"
        with open(tmp, "w") as fs:
            json.dump(self.data, fs, indent=4)
        os.replace(tmp, self.db_file)  # atomic write, no half-written file

    # ---------- pin hashing ----------
    @staticmethod
    def _hash_pin(pin):
        salt = os.urandom(8).hex()
        digest = hashlib.sha256((salt + str(pin)).encode()).hexdigest()
        return f"{salt}${digest}"

    @staticmethod
    def _check_pin(pin, stored):
        # Old records from the original program stored the PIN as a plain int
        if isinstance(stored, int) or "$" not in str(stored):
            return str(stored) == str(pin)
        salt, digest = stored.split("$", 1)
        test = hashlib.sha256((salt + str(pin)).encode()).hexdigest()
        return hmac.compare_digest(test, digest)

    # ---------- validators ----------
    @staticmethod
    def _v_name(name):
        if not name:
            raise BankError("Name cannot be empty.")
        return name

    @staticmethod
    def _v_age(age):
        if not age.isdigit():
            raise BankError("Age must be a number.")
        if int(age) < 18:
            raise BankError("You must be at least 18 years old.")
        return int(age)

    @staticmethod
    def _v_contact(contact):
        if not re.fullmatch(r"\d{10}", contact):
            raise BankError("Contact number must be exactly 10 digits.")
        return contact  # kept as text so leading zeros are not lost

    @staticmethod
    def _v_email(email):
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            raise BankError("Please enter a valid email address.")
        return email

    @staticmethod
    def _v_pin(pin):
        if not re.fullmatch(r"\d{4}", pin):
            raise BankError("PIN must be exactly 4 digits.")
        return pin

    @staticmethod
    def _v_amount(amount):
        try:
            value = int(amount)
        except ValueError:
            raise BankError("Amount must be a whole number.")
        if value <= 0:
            raise BankError("Amount must be greater than zero.")
        return value

    # ---------- helpers ----------
    def _generate_account_no(self):
        existing = {u["accountNo"] for u in self.data}
        while True:
            digits = random.choices(string.digits, k=3)
            alpha = random.choices(string.ascii_letters, k=2)
            special = random.choices("!@#$%^&*()", k=2)
            chars = digits + alpha + special
            random.shuffle(chars)
            acc = "".join(chars)
            if acc not in existing:
                return acc

    def _authenticate(self, account_no, pin):
        for user in self.data:
            if user["accountNo"] == account_no and self._check_pin(pin, user["pin"]):
                # Upgrade old plain-text PIN to a hashed one
                if "$" not in str(user["pin"]):
                    user["pin"] = self._hash_pin(pin)
                    self._save()
                return user
        raise BankError("Invalid account number or PIN.")

    # ---------- operations ----------
    def create_account(self, name, age, contact, email, pin):
        info = {
            "name": self._v_name(name),
            "age": self._v_age(age),
            "contact": self._v_contact(contact),
            "email": self._v_email(email),
            "pin": self._hash_pin(self._v_pin(pin)),
            "accountNo": self._generate_account_no(),
            "balance": 0,
        }
        self.data.append(info)
        self._save()
        return info["accountNo"]

    def deposit(self, account_no, pin, amount):
        user = self._authenticate(account_no, pin)
        amount = self._v_amount(amount)
        if amount > MAX_DEPOSIT:
            raise BankError(f"You can deposit at most {MAX_DEPOSIT} at a time.")
        user["balance"] += amount
        self._save()
        return user["balance"]

    def withdraw(self, account_no, pin, amount):
        user = self._authenticate(account_no, pin)
        amount = self._v_amount(amount)
        if user["balance"] < amount:
            raise BankError("Insufficient funds.")
        user["balance"] -= amount
        self._save()
        return user["balance"]

    def get_details(self, account_no, pin):
        user = self._authenticate(account_no, pin)
        return {k: v for k, v in user.items() if k != "pin"}

    def delete_account(self, account_no, pin):
        user = self._authenticate(account_no, pin)
        self.data.remove(user)
        self._save()

    def update_details(self, account_no, pin, name="", age="", contact="",
                       email="", new_pin=""):
        user = self._authenticate(account_no, pin)
        changes = {}
        # Validate everything first, apply only if all fields are OK
        if name:
            changes["name"] = self._v_name(name)
        if age:
            changes["age"] = self._v_age(age)
        if contact:
            changes["contact"] = self._v_contact(contact)
        if email:
            changes["email"] = self._v_email(email)
        if new_pin:
            changes["pin"] = self._hash_pin(self._v_pin(new_pin))
        if not changes:
            raise BankError("Nothing to update - fill at least one field.")
        user.update(changes)
        self._save()


# --------------------------------------------------------------------------
# GUI
# --------------------------------------------------------------------------
class FormTab(ttk.Frame):
    """A reusable tab: title + labelled entries + one submit button."""

    def __init__(self, parent, title, fields, button_text, on_submit,
                 clear_on_success=True, show_output=False):
        super().__init__(parent, padding=20)
        self.on_submit = on_submit
        self.clear_on_success = clear_on_success
        self.vars = {}

        ttk.Label(self, text=title, font=("Segoe UI", 14, "bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 15))

        for i, (key, label, secret) in enumerate(fields, start=1):
            ttk.Label(self, text=label).grid(row=i, column=0, sticky="e",
                                             padx=(0, 10), pady=5)
            var = tk.StringVar()
            entry = ttk.Entry(self, textvariable=var, width=32,
                              show="*" if secret else "")
            entry.grid(row=i, column=1, sticky="w", pady=5)
            entry.bind("<Return>", lambda _e: self.submit())
            self.vars[key] = var

        row = len(fields) + 1
        ttk.Button(self, text=button_text, command=self.submit).grid(
            row=row, column=1, sticky="w", pady=15)

        self.output = None
        if show_output:
            self.output = tk.Text(self, height=8, width=45, state="disabled",
                                  relief="solid", borderwidth=1)
            self.output.grid(row=row + 1, column=0, columnspan=2, sticky="w")

    def values(self):
        return {k: v.get().strip() for k, v in self.vars.items()}

    def clear(self):
        for var in self.vars.values():
            var.set("")

    def set_output(self, text):
        self.output.config(state="normal")
        self.output.delete("1.0", "end")
        self.output.insert("1.0", text)
        self.output.config(state="disabled")

    def submit(self):
        try:
            result = self.on_submit(self.values())
        except BankError as err:
            messagebox.showerror("Error", str(err))
            return
        if result is False:  # handler cancelled (e.g. user clicked "No")
            return
        if self.output is not None and isinstance(result, str):
            self.set_output(result)
        if self.clear_on_success:
            self.clear()


class BankApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Bank Management System")
        self.geometry("560x520")
        self.resizable(False, False)
        self.bank = Bank()

        if self.bank.load_error:
            messagebox.showwarning(
                "Data file problem",
                self.bank.load_error + "\n\nThe old file was saved as data.json.bak.")

        ttk.Label(self, text="Bank Management System",
                  font=("Segoe UI", 18, "bold")).pack(pady=(15, 5))

        notebook = ttk.Notebook(self)
        notebook.pack(fill="both", expand=True, padx=10, pady=10)

        acc_pin = [("acc", "Account number:", False), ("pin", "4-digit PIN:", True)]

        notebook.add(FormTab(
            notebook, "Create Account",
            [("name", "Name:", False), ("age", "Age:", False),
             ("contact", "Contact (10 digits):", False),
             ("email", "Email:", False), ("pin", "4-digit PIN:", True)],
            "Create Account", self.do_create), text="Create")

        notebook.add(FormTab(
            notebook, "Deposit Money",
            acc_pin + [("amount", "Amount:", False)],
            "Deposit", self.do_deposit), text="Deposit")

        notebook.add(FormTab(
            notebook, "Withdraw Money",
            acc_pin + [("amount", "Amount:", False)],
            "Withdraw", self.do_withdraw), text="Withdraw")

        notebook.add(FormTab(
            notebook, "Account Details", acc_pin, "Show Details",
            self.do_details, clear_on_success=False, show_output=True),
            text="Details")

        notebook.add(FormTab(
            notebook, "Update Details (leave blank = no change)",
            acc_pin + [("name", "New name:", False), ("age", "New age:", False),
                       ("contact", "New contact:", False),
                       ("email", "New email:", False),
                       ("new_pin", "New PIN:", True)],
            "Update", self.do_update), text="Update")

        notebook.add(FormTab(
            notebook, "Delete Account", acc_pin, "Delete Account",
            self.do_delete), text="Delete")

    # ---------- handlers ----------
    def do_create(self, v):
        acc = self.bank.create_account(v["name"], v["age"], v["contact"],
                                       v["email"], v["pin"])
        messagebox.showinfo(
            "Account created",
            f"Account created successfully!\n\nYour account number is:\n{acc}\n\n"
            "Please note it down - you need it to log in.")
        self.clipboard_clear()
        self.clipboard_append(acc)  # convenience: account number copied

    def do_deposit(self, v):
        bal = self.bank.deposit(v["acc"], v["pin"], v["amount"])
        messagebox.showinfo("Success", f"Money deposited successfully.\nNew balance: {bal}")

    def do_withdraw(self, v):
        bal = self.bank.withdraw(v["acc"], v["pin"], v["amount"])
        messagebox.showinfo("Success", f"Money withdrawn successfully.\nNew balance: {bal}")

    def do_details(self, v):
        details = self.bank.get_details(v["acc"], v["pin"])
        return "\n".join(f"{k} -> {val}" for k, val in details.items())

    def do_update(self, v):
        self.bank.update_details(v["acc"], v["pin"], name=v["name"], age=v["age"],
                                 contact=v["contact"], email=v["email"],
                                 new_pin=v["new_pin"])
        messagebox.showinfo("Success", "Details updated successfully.")

    def do_delete(self, v):
        # Verify credentials first so wrong PIN gives an error, not a prompt
        self.bank.get_details(v["acc"], v["pin"])
        if not messagebox.askyesno("Confirm",
                                   "Do you really want to delete your account?\n"
                                   "This cannot be undone."):
            return False
        self.bank.delete_account(v["acc"], v["pin"])
        messagebox.showinfo("Success", "Account deleted successfully.")


if __name__ == "__main__":
    BankApp().mainloop()