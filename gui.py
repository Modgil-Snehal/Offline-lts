import queue
import shutil
import subprocess
import threading
import tkinter.font as tkfont
from tkinter import messagebox

import customtkinter as ctk
from PIL import Image, ImageDraw

from translation_engine import OfflineTranslator

LANGUAGES = {
    "English": "eng_Latn",
    "Hindi": "hin_Deva",
    "Tamil": "tam_Taml",
    "Telugu": "tel_Telu",
    "Bengali": "ben_Beng",
    "Marathi": "mar_Deva",
    "Gujarati": "guj_Gujr",
    "Punjabi": "pan_Guru",
    "Kannada": "kan_Knda",
    "Malayalam": "mal_Mlym",
    "Odia": "ory_Orya",
    "Assamese": "asm_Beng",
    "Urdu": "urd_Arab",
    "Nepali": "npi_Deva",
    "Sanskrit": "san_Deva",
    "Maithili": "mai_Deva",
}

SCRIPT_FONT_CANDIDATES = {
    "Latn": ["Inter", "Segoe UI", "Ubuntu", "Noto Sans", "DejaVu Sans", "Arial"],
    "Deva": ["Noto Sans Devanagari", "Lohit Devanagari", "FreeSans", "Noto Sans"],
    "Taml": ["Noto Sans Tamil", "Lohit Tamil", "Noto Sans"],
    "Telu": ["Noto Sans Telugu", "Lohit Telugu", "Noto Sans"],
    "Beng": ["Noto Sans Bengali", "Lohit Bengali", "Noto Sans"],
    "Gujr": ["Noto Sans Gujarati", "Lohit Gujarati", "Noto Sans"],
    "Guru": ["Noto Sans Gurmukhi", "Lohit Punjabi", "Noto Sans"],
    "Knda": ["Noto Sans Kannada", "Lohit Kannada", "Noto Sans"],
    "Mlym": ["Noto Sans Malayalam", "Lohit Malayalam", "Noto Sans"],
    "Orya": ["Noto Sans Oriya", "Lohit Oriya", "Noto Sans"],
    "Arab": ["Noto Sans Arabic", "Noto Naskh Arabic", "Noto Sans"],
}
UI_FALLBACK_FONT = "DejaVu Sans"

C_BG = ("#f4f6fb", "#0f1117")
C_CARD = ("#ffffff", "#181b24")
C_CARD_BORDER = ("#e3e7ef", "#262b38")
C_INPUT = ("#f8f9fc", "#12151d")
C_TEXT = ("#1c2233", "#e8eaf1")
C_MUTED = ("#6b7385", "#8b93a7")
C_ACCENT = ("#4f46e5", "#6366f1")
C_ACCENT_HOVER = ("#4338ca", "#4f46e5")
C_SECONDARY = ("#eceefb", "#232846")
C_SECONDARY_HOVER = ("#dfe3f7", "#2d3358")
C_OK = "#22c55e"
C_BUSY = "#f59e0b"
C_ERR = "#ef4444"


def make_icon(kind, color, px=18, scale=6):
    """Draw a crisp copy / check icon with PIL (no icon font or image files needed)."""
    s = px * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    w = max(2, int(s * 0.09))
    if kind == "copy":
        r = int(s * 0.12)
        d.rounded_rectangle([s * 0.30, s * 0.30, s * 0.88, s * 0.88], r, outline=color, width=w)
        # back sheet: only its top and left edges peek out behind the front one
        d.line([(s * 0.12, s * 0.70), (s * 0.12, s * 0.20), (s * 0.20, s * 0.12)], fill=color, width=w)
        d.line([(s * 0.20, s * 0.12), (s * 0.70, s * 0.12), (s * 0.70, s * 0.30)], fill=color, width=w)
    else:  # check
        d.line([(s * 0.18, s * 0.54), (s * 0.40, s * 0.76), (s * 0.84, s * 0.26)],
               fill=color, width=w + 2, joint="curve")
    return img.resize((px, px), Image.LANCZOS)


def script_of(lang_code):
    """'hin_Deva' -> 'Deva' (falls back to 'Latn')."""
    return lang_code.split("_", 1)[1] if "_" in lang_code else "Latn"


# Script -> language code understood by fontconfig (`fc-list :lang=hi`).
SCRIPT_FC_LANG = {
    "Deva": "hi", "Taml": "ta", "Telu": "te", "Beng": "bn", "Gujr": "gu",
    "Guru": "pa", "Knda": "kn", "Mlym": "ml", "Orya": "or", "Arab": "ur",
}


class FontResolver:
    """Picks an installed font that really contains the glyphs for a script.

    Tk draws empty boxes when the chosen font has no glyphs for the script, so
    on Linux we ask fontconfig which families cover the language and only use
    those. Returns None for a script when no suitable font is installed.
    """

    def __init__(self):
        self._installed = set(tkfont.families())
        self._cache = {}

    def _fontconfig_families(self, script):
        lang = SCRIPT_FC_LANG.get(script)
        if not lang or not shutil.which("fc-list"):
            return []
        try:
            out = subprocess.run(
                ["fc-list", f":lang={lang}", "family"],
                capture_output=True, text=True, timeout=5,
            ).stdout
        except Exception:
            return []
        names = []
        for line in out.splitlines():
            for name in line.split(","):
                name = name.strip()
                if name and name not in names:
                    names.append(name)
        return names

    def for_script(self, script):
        if script in self._cache:
            return self._cache[script]
        candidates = SCRIPT_FONT_CANDIDATES.get(script, [])
        if script == "Latn":
            found = next((f for f in candidates if f in self._installed), UI_FALLBACK_FONT)
        else:
            covering = [f for f in self._fontconfig_families(script) if f in self._installed]
            found = (
                next((f for f in candidates if f in covering), None)
                or (covering[0] if covering else None)
                # no fontconfig info: trust the candidate list
                or (None if shutil.which("fc-list") else
                    next((f for f in candidates if f in self._installed), None))
            )
        self._cache[script] = found
        return found

    def for_lang_code(self, lang_code):
        return self.for_script(script_of(lang_code))


class TranslatorApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        ctk.set_appearance_mode("system")
        ctk.set_default_color_theme("blue")

        self.title("Offline Indian Language Translator")
        self.geometry("1100x660")
        self.minsize(820, 520)
        self.configure(fg_color=C_BG)

        self.fonts = FontResolver()
        self.ui = self.fonts.for_script("Latn")
        self.translator = None
        self.model_ready = False
        self._results = queue.Queue()
        self._warned_scripts = set()

        # (light, dark) icon variants so they match the active theme
        self.icon_copy = ctk.CTkImage(
            make_icon("copy", "#6b7385"), make_icon("copy", "#aab1c5"), size=(18, 18))
        self.icon_check = ctk.CTkImage(
            make_icon("check", "#16a34a"), make_icon("check", "#22c55e"), size=(18, 18))

        self._build_header()
        self._build_body()
        self._build_footer()

        self._set_status("Loading models...", "busy")
        threading.Thread(target=self._load_model_worker, daemon=True).start()
        self.after(80, self._poll_results)

    # ------------------------------------------------------------ fonts
    def _font(self, size, weight="normal", family=None):
        return ctk.CTkFont(family=family or self.ui, size=size, weight=weight)

    # ----------------------------------------------------------- layout
    def _build_header(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=28, pady=(22, 10))
        header.grid_columnconfigure(0, weight=1)

        titles = ctk.CTkFrame(header, fg_color="transparent")
        titles.grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(
            titles, text="Offline Translator", font=self._font(26, "bold"), text_color=C_TEXT
        ).grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(
            titles,
            text="Private, on-device translation for Indian languages",
            font=self._font(13),
            text_color=C_MUTED,
        ).grid(row=1, column=0, sticky="w")

        right = ctk.CTkFrame(header, fg_color="transparent")
        right.grid(row=0, column=1, sticky="e")

        pill = ctk.CTkFrame(
            right, corner_radius=20, fg_color=C_CARD, border_width=1, border_color=C_CARD_BORDER
        )
        pill.grid(row=0, column=0, padx=(0, 14))
        self.status_dot = ctk.CTkLabel(pill, text="\u25cf", font=self._font(14), text_color=C_BUSY)
        self.status_dot.grid(row=0, column=0, padx=(14, 4), pady=6)
        self.status_label = ctk.CTkLabel(
            pill, text="Starting...", font=self._font(12), text_color=C_TEXT
        )
        self.status_label.grid(row=0, column=1, padx=(0, 14), pady=6)

        self.theme_switch = ctk.CTkSegmentedButton(
            right,
            values=["System", "Light", "Dark"],
            command=lambda v: ctk.set_appearance_mode(v.lower()),
            font=self._font(12),
            selected_color=C_ACCENT,
            selected_hover_color=C_ACCENT_HOVER,
        )
        self.theme_switch.set("System")
        self.theme_switch.grid(row=0, column=1)

        # Slim activity bar, only visible while loading / translating.
        self.progress = ctk.CTkProgressBar(
            self, mode="indeterminate", height=3, progress_color=C_ACCENT, fg_color=C_BG
        )
        self.progress.grid(row=0, column=0, sticky="sew", padx=28)
        self.progress.start()

    def _build_body(self):
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=28, pady=(6, 6))
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(0, weight=1, uniform="cards")
        body.grid_columnconfigure(1, weight=0)
        body.grid_columnconfigure(2, weight=1, uniform="cards")

        self.src_var = ctk.StringVar(value="English")
        self.tgt_var = ctk.StringVar(value="Hindi")

        self.input_box, self.input_count = self._build_card(
            body, 0, "From", self.src_var, editable=True,
            on_lang=self._on_source_changed,
        )
        self.output_box, self.output_count = self._build_card(
            body, 2, "To", self.tgt_var, editable=False,
            on_lang=self._on_target_changed,
        )

        swap_col = ctk.CTkFrame(body, fg_color="transparent")
        swap_col.grid(row=0, column=1, sticky="ns", padx=10)
        swap_col.grid_rowconfigure(0, weight=1)
        swap_col.grid_rowconfigure(2, weight=1)
        ctk.CTkButton(
            swap_col, text="\u21c4", width=46, height=46, corner_radius=23,
            font=self._font(18, "bold"), fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER,
            text_color="white", command=self._on_swap,
        ).grid(row=1, column=0)

        self.input_box.bind("<KeyRelease>", lambda _e: self._update_counts())
        self.input_box.bind("<Control-Return>", self._on_ctrl_enter)

    def _build_card(self, parent, column, title, lang_var, editable, on_lang):
        card = ctk.CTkFrame(
            parent, corner_radius=18, fg_color=C_CARD, border_width=1, border_color=C_CARD_BORDER
        )
        card.grid(row=0, column=column, sticky="nsew")
        card.grid_rowconfigure(1, weight=1)
        card.grid_columnconfigure(0, weight=1)

        top = ctk.CTkFrame(card, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew", padx=18, pady=(16, 8))
        top.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(
            top, text=title.upper(), font=self._font(11, "bold"), text_color=C_MUTED
        ).grid(row=0, column=0, sticky="w")
        ctk.CTkOptionMenu(
            top, variable=lang_var, values=list(LANGUAGES.keys()), command=on_lang,
            width=170, height=34, corner_radius=10, font=self._font(13, "bold"),
            dropdown_font=self._font(13), fg_color=C_SECONDARY, button_color=C_SECONDARY,
            button_hover_color=C_SECONDARY_HOVER, text_color=C_TEXT,
            dropdown_text_color=C_TEXT, dropdown_fg_color=C_CARD,
            dropdown_hover_color=C_SECONDARY_HOVER,
        ).grid(row=0, column=1, sticky="e")

        box = ctk.CTkTextbox(
            card, wrap="word", corner_radius=12, border_width=1, border_color=C_CARD_BORDER,
            fg_color=C_INPUT, text_color=C_TEXT, font=self._font(16),
        )
        box.grid(row=1, column=0, sticky="nsew", padx=18, pady=(0, 6))
        if not editable:
            box.configure(state="disabled")

        bottom = ctk.CTkFrame(card, fg_color="transparent")
        bottom.grid(row=2, column=0, sticky="ew", padx=18, pady=(0, 12))
        bottom.grid_columnconfigure(1, weight=1)

        copy_btn = ctk.CTkButton(
            bottom, text="", image=self.icon_copy, width=34, height=34, corner_radius=10,
            fg_color="transparent", hover_color=C_SECONDARY_HOVER,
        )
        copy_btn.configure(command=lambda: self._copy_from(box, copy_btn))
        copy_btn.grid(row=0, column=0, sticky="w")

        count = ctk.CTkLabel(bottom, text="0 characters", font=self._font(11), text_color=C_MUTED)
        count.grid(row=0, column=1, sticky="e", padx=(0, 4))
        return box, count

    def _build_footer(self):
        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.grid(row=2, column=0, sticky="ew", padx=28, pady=(8, 22))
        footer.grid_columnconfigure(0, weight=1)
        footer.grid_columnconfigure(3, weight=1)

        ctk.CTkLabel(
            footer, text="Ctrl + Enter to translate", font=self._font(12), text_color=C_MUTED
        ).grid(row=0, column=0, sticky="w")

        ctk.CTkButton(
            footer, text="Clear", width=100, height=42, corner_radius=12,
            font=self._font(14, "bold"), fg_color=C_SECONDARY, hover_color=C_SECONDARY_HOVER,
            text_color=C_TEXT, command=self._on_clear,
        ).grid(row=0, column=1, padx=6)

        self.translate_btn = ctk.CTkButton(
            footer, text="Translate", width=170, height=42, corner_radius=12,
            font=self._font(15, "bold"), fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER,
            text_color="white", command=self._on_translate, state="disabled",
        )
        self.translate_btn.grid(row=0, column=2, padx=(6, 0))

    # ------------------------------------------------------ model / work
    def _load_model_worker(self):
        try:
            self._results.put(("model", OfflineTranslator(), None))
        except Exception as exc:
            self._results.put(("model", None, exc))

    def _translate_worker(self, text, src, tgt):
        try:
            self._results.put(("translation", self.translator.translate(text, src, tgt), tgt))
        except Exception as exc:
            self._results.put(("error", exc, tgt))

    def _poll_results(self):
        """Receive results from worker threads on the UI thread."""
        try:
            while True:
                kind, payload, extra = self._results.get_nowait()
                if kind == "model":
                    self._on_model_loaded(payload, extra)
                elif kind == "translation":
                    self._on_translation_done(payload, extra)
                else:
                    self._set_status("Translation failed", "error")
                    self.translate_btn.configure(state="normal")
                    messagebox.showerror("Translation Error", str(payload))
        except queue.Empty:
            pass
        self.after(80, self._poll_results)

    def _on_model_loaded(self, translator, error):
        if error is not None:
            self._set_status("Failed to load models", "error")
            messagebox.showerror("Model Load Error", str(error))
            return
        self.translator = translator
        self.model_ready = True
        self.translate_btn.configure(state="normal")
        self._set_status("Ready", "ok")

    def _on_translation_done(self, result, tgt_code):
        self.translate_btn.configure(state="normal")
        self._set_output_font(tgt_code)
        self._set_output(result)
        self._set_status("Ready", "ok")

    # ---------------------------------------------------------- actions
    def _on_ctrl_enter(self, _event):
        self._on_translate()
        return "break"  # don't insert a newline

    def _on_translate(self):
        if not self.model_ready:
            return
        text = self.input_box.get("1.0", "end").strip()
        if not text:
            self._set_status("Type something to translate", "busy", spin=False)
            return
        src_name, tgt_name = self.src_var.get(), self.tgt_var.get()
        if src_name == tgt_name:
            self._set_status("Pick two different languages", "error", spin=False)
            return

        self.translate_btn.configure(state="disabled")
        self._set_status("Translating...", "busy")
        threading.Thread(
            target=self._translate_worker,
            args=(text, LANGUAGES[src_name], LANGUAGES[tgt_name]),
            daemon=True,
        ).start()

    def _on_clear(self):
        self.input_box.delete("1.0", "end")
        self._set_output("")
        self._update_counts()

    def _copy_from(self, box, button):
        content = box.get("1.0", "end").strip()
        if not content:
            self._set_status("Nothing to copy", "busy", spin=False)
            return
        self.clipboard_clear()
        self.clipboard_append(content)
        self._set_status("Copied to clipboard", "ok", spin=False)
        button.configure(image=self.icon_check)
        self.after(1400, lambda: button.configure(image=self.icon_copy))

    def _on_swap(self):
        src, tgt = self.src_var.get(), self.tgt_var.get()
        self.src_var.set(tgt)
        self.tgt_var.set(src)

        in_text = self.input_box.get("1.0", "end").strip()
        out_text = self.output_box.get("1.0", "end").strip()
        self.input_box.delete("1.0", "end")
        self.input_box.insert("1.0", out_text)
        self._set_output(in_text)
        self._on_source_changed(tgt)
        self._on_target_changed(tgt)
        self._update_counts()

    def _on_target_changed(self, _value):
        self._set_output_font(LANGUAGES[self.tgt_var.get()])

    # ---------------------------------------------------------- helpers
    def _set_output(self, text):
        self.output_box.configure(state="normal")
        self.output_box.delete("1.0", "end")
        if text:
            self.output_box.insert("1.0", text)
        self.output_box.configure(state="disabled")
        self._update_counts()

    def _apply_font(self, box, lang_code, size):
        """Set the box font for a language; warn once per script if none is installed."""
        script = script_of(lang_code)
        family = self.fonts.for_script(script)
        if family is None:
            family = self.ui
            if script not in self._warned_scripts:
                self._warned_scripts.add(script)
                self._set_status("No font installed for this script", "error", spin=False)
                messagebox.showwarning(
                    "Font missing",
                    "No installed font can display this script, so it will show as empty boxes.\n\n"
                    "Install Noto fonts, then restart the app:\n"
                    "sudo apt install fonts-noto fonts-lohit-deva fonts-lohit-taml",
                )
        box.configure(font=self._font(size, family=family))

    def _set_output_font(self, tgt_code):
        self._apply_font(self.output_box, tgt_code, 17)

    def _on_source_changed(self, _value):
        self._apply_font(self.input_box, LANGUAGES[self.src_var.get()], 16)

    def _update_counts(self):
        n_in = len(self.input_box.get("1.0", "end").strip())
        n_out = len(self.output_box.get("1.0", "end").strip())
        self.input_count.configure(text=f"{n_in} characters")
        self.output_count.configure(text=f"{n_out} characters")

    def _set_status(self, message, state, spin=None):
        colour = {"ok": C_OK, "busy": C_BUSY, "error": C_ERR}[state]
        self.status_dot.configure(text_color=colour)
        self.status_label.configure(text=message)
        spinning = (state == "busy") if spin is None else spin
        if spinning:
            self.progress.grid()
            self.progress.start()
        else:
            self.progress.stop()
            self.progress.grid_remove()


def main():
    app = TranslatorApp()
    app.mainloop()


if __name__ == "__main__":
    main()