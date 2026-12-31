"""Option-key shortcuts on the Mac.

Tk there does not match "<Alt-...>" to the Option key, and with Option held it
reports the symbol the key would type (Option+F is "function"), so letters and
digits have to be recognised by the key itself.
"""
import tkinter as tk

# Mac virtual key codes
CODES = {"s": 1, "d": 2, "f": 3, "h": 4, "c": 8, "b": 11, "i": 34, "l": 37,
         "0": 29, "space": 49}
SHIFTED = {"parenright": "0"}           # typed with Shift on this key
BITS = {"Shift": 0x1, "Control": 0x4, "Command": 0x8, "Option": 0x10}
ANY = "<Option-KeyPress>"


def translate(bindings):
    """(ordinary bindings, {(held keys, key code): action}) for the Mac."""
    plain, coded = {}, {}
    for sequence, action in bindings.items():
        parts = sequence.strip("<>").split("-")
        mods, key = parts[:-1], parts[-1]
        mods = ["Option" if m == "Alt" else m for m in mods if m != "Key"]
        if "Option" not in mods:
            plain[sequence] = action
            continue
        if key in SHIFTED:
            key, mods = SHIFTED[key], mods + ["Shift"]
        elif len(key) == 1 and key.isupper():
            key, mods = key.lower(), mods + ["Shift"]
        if key in CODES:
            held = 0
            for name in mods:
                held |= BITS[name]
            coded[held, CODES[key]] = action
        else:
            plain["<" + "-".join(mods + [key]) + ">"] = action
    return plain, coded


def key_code(keycode, version=None):
    return keycode >> (24 if (version or tk.TkVersion) >= 9 else 16) & 0xff


def handler(coded, version=None):
    def press(event):
        action = coded.get((event.state & 0x1d, key_code(event.keycode,
                                                         version)))
        if action is None:
            return None                 # let accents and symbols be typed
        action()
        return "break"
    return press
