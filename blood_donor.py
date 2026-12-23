import tkinter as tk
from tkinter import messagebox
import sqlite3

# Database Connection
conn = sqlite3.connect("blood_donor.db")
cursor = conn.cursor()

cursor.execute("""
CREATE TABLE IF NOT EXISTS donors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT,
    age TEXT,
    phone TEXT,
    email TEXT,
    city TEXT,
    blood_group TEXT
)
""")

conn.commit()

# Main Window
root = tk.Tk()
root.title("Emergency Blood Donor Finder")
root.geometry("750x650")
root.configure(bg="#f5f5f5")

language = "English"

translations = {
    "English": {
        "title": "EMERGENCY BLOOD DONOR",
        "subtitle": "Save Lives By Donating Blood",
        "home": "HOME",
        "login": "LOGIN",
        "register": "DONOR REGISTRATION",
        "find": "FIND BLOOD",
        "request": "EMERGENCY REQUEST",
        "about": "ABOUT US",
        "welcome": "Welcome to Blood Donor Finder",
        "description": "Find blood donors during emergencies.",
        "submit": "SUBMIT",
        "search": "SEARCH"
    },

    "Tamil": {
        "title": "அவசர இரத்த தான உதவி",
        "subtitle": "இரத்த தானம் செய்து உயிர்களை காப்போம்",
        "home": "முகப்பு",
        "login": "உள்நுழைய",
        "register": "தானம் செய்பவர் பதிவு",
        "find": "இரத்தம் தேட",
        "request": "அவசர கோரிக்கை",
        "about": "எங்களை பற்றி",
        "welcome": "இரத்த தான உதவிக்கு வரவேற்கிறோம்",
        "description": "அவசர நேரத்தில் இரத்த தானம் செய்பவர்களை தேடுங்கள்.",
        "submit": "சமர்ப்பிக்க",
        "search": "தேடுக"
    },

    "Hindi": {
        "title": "आपातकालीन रक्तदाता",
        "subtitle": "रक्तदान करके जीवन बचाएं",
        "home": "होम",
        "login": "लॉगिन",
        "register": "दाता पंजीकरण",
        "find": "रक्त खोजें",
        "request": "आपातकालीन अनुरोध",
        "about": "हमारे बारे में",
        "welcome": "रक्तदाता खोज में आपका स्वागत है",
        "description": "आपातकाल में रक्तदाता खोजें।",
        "submit": "जमा करें",
        "search": "खोजें"
    }
}


# Clear Page
def clear():
    for widget in main.winfo_children():
        widget.destroy()


# Label Function
def label(text, size=14):
    tk.Label(
        main,
        text=text,
        font=("Arial", size, "bold"),
        bg="#f5f5f5"
    ).pack(pady=8)


# Entry Function
def entry():
    e = tk.Entry(main, width=35, font=("Arial", 12))
    e.pack(pady=5)
    return e


# Back Button
def back_button():
    tk.Button(
        main,
        text="BACK",
        width=15,
        command=home
    ).pack(pady=15)


# Home Page
def home():
    clear()
    t = translations[language]

    label(t["title"], 23)
    label(t["subtitle"], 14)
    label(t["welcome"], 18)
    label(t["description"], 12)

    buttons = [
        ("login", login_page),
        ("register", register_page),
        ("find", find_page),
        ("request", request_page),
        ("about", about_page)
    ]

    for key, function in buttons:
        tk.Button(
            main,
            text=t[key],
            width=30,
            bg="#d71920",
            fg="white",
            font=("Arial", 12, "bold"),
            command=function
        ).pack(pady=7)

    label("SELECT LANGUAGE")

    for lang in ["English", "Tamil", "Hindi"]:
        tk.Button(
            main,
            text=lang,
            command=lambda l=lang: change_language(l)
        ).pack(side="left", padx=35)


# Change Language
def change_language(lang):
    global language
    language = lang
    home()


# Login Page
def login_page():
    clear()
    label("LOGIN", 22)

    label("Email")
    email = entry()

    label("Password")
    password = tk.Entry(main, width=35, show="*")
    password.pack(pady=5)

    def login():
        if email.get() and password.get():
            messagebox.showinfo("Login", "Demo Login Successful")
        else:
            messagebox.showwarning("Warning", "Fill all details")

    tk.Button(
        main,
        text="LOGIN",
        command=login
    ).pack(pady=15)

    back_button()


# Donor Registration
def register_page():
    clear()
    label("DONOR REGISTRATION", 20)

    label("Name")
    name = entry()

    label("Age")
    age = entry()

    label("Phone")
    phone = entry()

    label("Email")
    email = entry()

    label("City")
    city = entry()

    label("Blood Group")

    blood = tk.StringVar(value="A+")

    tk.OptionMenu(
        main, blood,
        "A+", "A-", "B+", "B-",
        "O+", "O-", "AB+", "AB-"
    ).pack()

    def save_donor():
        if not name.get() or not age.get() or not phone.get() or not city.get():
            messagebox.showwarning("Warning", "Fill all required details")
            return

        cursor.execute("""
            INSERT INTO donors
            (name, age, phone, email, city, blood_group)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            name.get(),
            age.get(),
            phone.get(),
            email.get(),
            city.get(),
            blood.get()
        ))

        conn.commit()

        messagebox.showinfo(
            "Success",
            "Donor Registered Successfully!"
        )

    tk.Button(
        main,
        text="REGISTER",
        command=save_donor
    ).pack(pady=15)

    back_button()


# Find Blood Page
def find_page():
    clear()
    label("FIND BLOOD", 22)

    label("Select Blood Group")

    blood = tk.StringVar(value="A+")

    tk.OptionMenu(
        main, blood,
        "A+", "A-", "B+", "B-",
        "O+", "O-", "AB+", "AB-"
    ).pack()

    label("Enter City")
    city = entry()

    def search_donors():
        cursor.execute("""
            SELECT name, phone, city, blood_group
            FROM donors
            WHERE blood_group = ? AND city = ?
        """, (blood.get(), city.get().strip()))

        results = cursor.fetchall()

        if results:
            message = ""

            for donor in results:
                message += (
                    "Name: " + donor[0] +
                    "\nPhone: " + donor[1] +
                    "\nCity: " + donor[2] +
                    "\nBlood Group: " + donor[3] +
                    "\n\n"
                )

            messagebox.showinfo("Donors Found", message)

        else:
            messagebox.showinfo(
                "Search Result",
                "No donors found."
            )

    tk.Button(
        main,
        text="SEARCH",
        command=search_donors
    ).pack(pady=15)

    back_button()


# Emergency Request Page
def request_page():
    clear()
    label("EMERGENCY BLOOD REQUEST", 20)

    label("Patient Name")
    name = entry()

    label("Contact Number")
    phone = entry()

    label("Hospital Name")
    hospital = entry()

    label("City")
    city = entry()

    label("Blood Group")

    blood = tk.StringVar(value="A+")

    tk.OptionMenu(
        main, blood,
        "A+", "A-", "B+", "B-",
        "O+", "O-", "AB+", "AB-"
    ).pack()

    def submit_request():
        if not name.get() or not phone.get() or not hospital.get() or not city.get():
            messagebox.showwarning(
                "Warning",
                "Fill all details"
            )
            return

        messagebox.showinfo(
            "Success",
            "Emergency Request Submitted Successfully!"
        )

    tk.Button(
        main,
        text="SUBMIT REQUEST",
        command=submit_request
    ).pack(pady=15)

    back_button()


# About Us Page
def about_page():
    clear()
    label("ABOUT US", 22)

    label(
        "AI Based Emergency Blood Donor Finder",
        15
    )

    tk.Label(
        main,
        text=(
            "Our mission is to connect people\n"
            "with blood donors during emergencies.\n\n"
            "This application helps users\n"
            "find blood donors based on blood group\n"
            "and city."
        ),
        font=("Arial", 13),
        bg="#f5f5f5"
    ).pack(pady=20)

    back_button()


# Main Frame
main = tk.Frame(root, bg="#f5f5f5")
main.pack(fill="both", expand=True)

# Start Application
home()

root.mainloop()
