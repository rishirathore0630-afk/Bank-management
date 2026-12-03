"""
Bank Management System - Streamlit web app
Run with:  streamlit run bank_streamlit.py
Uses the same data.json file as the Tkinter version.
"""

import hashlib
import hmac
import json
import os
import random
import re
import string
import threading

import streamlit as st

DB_FILE = "data.json"
MAX_DEPOSIT = 10000


class BankError(Exception):
    """Raised for any validation / business-rule problem."""


# --------------------------------------------------------------------------
# Backend
# --------------------------------------------------------------------------
class Bank:
    def __init__(self, db_file=DB_FILE):
        self.db_file = db_file
        self.load_error = None
        self.lock = threading.Lock()  # several browser sessions share one Bank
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
        os.replace(tmp, self.db_file)

    # ---------- pin hashing ----------
    @staticmethod
    def _hash_pin(pin):
        salt = os.urandom(8).hex()
        digest = hashlib.sha256((salt + str(pin)).encode()).hexdigest()
        return f"{salt}${digest}"

    @staticmethod
    def _check_pin(pin, stored):
        if isinstance(stored, int) or "$" not in str(stored):
            return str(stored) == str(pin)  # old plain-text record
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
        return contact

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

    # ---------- helpers ----------
    def _generate_account_no(self):
        existing = {u["accountNo"] for u in self.data}
        while True:
            chars = (random.choices(string.digits, k=3)
                     + random.choices(string.ascii_letters, k=2)
                     + random.choices("!@#$%^&*()", k=2))
            random.shuffle(chars)
            acc = "".join(chars)
            if acc not in existing:
                return acc

    def _authenticate(self, account_no, pin):
        for user in self.data:
            if user["accountNo"] == account_no and self._check_pin(pin, user["pin"]):
                if "$" not in str(user["pin"]):  # upgrade old plain PIN
                    user["pin"] = self._hash_pin(pin)
                    self._save()
                return user
        raise BankError("Invalid account number or PIN.")

    @staticmethod
    def _amount(value, max_value=None):
        if value <= 0:
            raise BankError("Amount must be greater than zero.")
        if max_value and value > max_value:
            raise BankError(f"You can deposit at most {max_value} at a time.")
        return value

    # ---------- operations ----------
    def create_account(self, name, age, contact, email, pin):
        with self.lock:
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
        with self.lock:
            user = self._authenticate(account_no, pin)
            user["balance"] += self._amount(amount, MAX_DEPOSIT)
            self._save()
            return user["balance"]

    def withdraw(self, account_no, pin, amount):
        with self.lock:
            user = self._authenticate(account_no, pin)
            amount = self._amount(amount)
            if user["balance"] < amount:
                raise BankError("Insufficient funds.")
            user["balance"] -= amount
            self._save()
            return user["balance"]

    def get_details(self, account_no, pin):
        with self.lock:
            user = self._authenticate(account_no, pin)
            return {k: v for k, v in user.items() if k != "pin"}

    def delete_account(self, account_no, pin):
        with self.lock:
            user = self._authenticate(account_no, pin)
            self.data.remove(user)
            self._save()

    def update_details(self, account_no, pin, name="", age="", contact="",
                       email="", new_pin=""):
        with self.lock:
            user = self._authenticate(account_no, pin)
            changes = {}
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


@st.cache_resource
def get_bank():
    """One shared Bank object for all browser sessions."""
    return Bank()


# --------------------------------------------------------------------------
# UI
# --------------------------------------------------------------------------
st.set_page_config(page_title="Bank Management System", page_icon="🏦")
bank = get_bank()

st.title("🏦 Bank Management System")
if bank.load_error:
    st.warning(bank.load_error + " The old file was saved as data.json.bak.")

menu = st.sidebar.radio(
    "Menu",
    ["Create Account", "Deposit Money", "Withdraw Money",
     "Show Details", "Update Details", "Delete Account"],
)


def credentials():
    """Account number + PIN inputs used by most forms."""
    c1, c2 = st.columns(2)
    acc = c1.text_input("Account number").strip()
    pin = c2.text_input("4-digit PIN", type="password", max_chars=4)
    return acc, pin


def run(action, success_msg=None):
    """Run a bank operation and show errors nicely."""
    try:
        result = action()
    except BankError as err:
        st.error(str(err))
        return None
    if success_msg:
        st.success(success_msg(result) if callable(success_msg) else success_msg)
    return result


# ---------------- Create ----------------
if menu == "Create Account":
    st.subheader("Create a new account")
    with st.form("create", clear_on_submit=False):
        name = st.text_input("Name").strip()
        age = st.text_input("Age").strip()
        contact = st.text_input("Contact number (10 digits)", max_chars=10).strip()
        email = st.text_input("Email ID").strip()
        pin = st.text_input("Choose a 4-digit PIN", type="password", max_chars=4)
        submitted = st.form_submit_button("Create Account")
    if submitted:
        acc = run(lambda: bank.create_account(name, age, contact, email, pin),
                  "Bank account created successfully!")
        if acc:
            st.info("Your account number (keep it safe, you need it to log in):")
            st.code(acc, language=None)

# ---------------- Deposit ----------------
elif menu == "Deposit Money":
    st.subheader("Deposit money")
    with st.form("deposit"):
        acc, pin = credentials()
        amount = st.number_input(f"Amount (max {MAX_DEPOSIT})", min_value=0,
                                 max_value=MAX_DEPOSIT, step=100, value=0)
        submitted = st.form_submit_button("Deposit")
    if submitted:
        run(lambda: bank.deposit(acc, pin, int(amount)),
            lambda bal: f"Money deposited successfully. New balance: {bal}")

# ---------------- Withdraw ----------------
elif menu == "Withdraw Money":
    st.subheader("Withdraw money")
    with st.form("withdraw"):
        acc, pin = credentials()
        amount = st.number_input("Amount", min_value=0, step=100, value=0)
        submitted = st.form_submit_button("Withdraw")
    if submitted:
        run(lambda: bank.withdraw(acc, pin, int(amount)),
            lambda bal: f"Money withdrawn successfully. New balance: {bal}")

# ---------------- Details ----------------
elif menu == "Show Details":
    st.subheader("Account details")
    with st.form("details"):
        acc, pin = credentials()
        submitted = st.form_submit_button("Show Details")
    if submitted:
        details = run(lambda: bank.get_details(acc, pin))
        if details:
            st.metric("Balance", details["balance"])
            st.table({
                "Field": ["Name", "Age", "Contact", "Email", "Account No"],
                "Value": [details["name"], details["age"], details["contact"],
                          details["email"], details["accountNo"]],
            })

# ---------------- Update ----------------
elif menu == "Update Details":
    st.subheader("Update details")
    st.caption("Leave a field empty if you don't want to change it. "
               "Account number and balance cannot be changed.")
    with st.form("update"):
        acc, pin = credentials()
        new_name = st.text_input("New name").strip()
        new_age = st.text_input("New age").strip()
        new_contact = st.text_input("New contact (10 digits)", max_chars=10).strip()
        new_email = st.text_input("New email").strip()
        new_pin = st.text_input("New PIN", type="password", max_chars=4)
        submitted = st.form_submit_button("Update")
    if submitted:
        run(lambda: bank.update_details(acc, pin, new_name, new_age,
                                        new_contact, new_email, new_pin),
            "Details updated successfully.")

# ---------------- Delete ----------------
elif menu == "Delete Account":
    st.subheader("Delete account")
    st.warning("This permanently deletes your account and cannot be undone.")
    with st.form("delete"):
        acc, pin = credentials()
        confirm = st.checkbox("Yes, I really want to delete my account")
        submitted = st.form_submit_button("Delete Account")
    if submitted:
        if not confirm:
            st.info("Tick the confirmation box to delete the account.")
        else:
            run(lambda: bank.delete_account(acc, pin),
                "Account deleted successfully.")