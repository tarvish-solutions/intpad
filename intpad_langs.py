"""More languages, and languages you define yourself.

A definition is keywords, a line comment, a block comment and the file
endings. LanguageFeatures is mixed into the main application class.
"""
import json
import tkinter as tk

from intpad_ui import PillButton, messagebox
from intpad_widgets import entry

# name | file endings or names | line comment | block comment | keywords
TABLE = r"""
ActionScript|.as|//|/* */|class extends function import interface package public private var const new return if else for while
Ada|.adb .ads|--||abort abs access all and array at begin body case constant declare delta else elsif end entry exception exit for function generic goto if in is limited loop mod new not null of or others out package pragma private procedure protected raise range record rem renames return reverse select separate subtype task terminate then type until use when while with xor
Assembly|.asm .s|;||mov push pop call ret jmp je jne jz jnz add sub mul div inc dec cmp and or xor not shl shr lea int nop section global
AutoHotkey|.ahk|;|/* */|if else loop while return global local static class new try catch
AutoIt|.au3|;||Func EndFunc If Then Else EndIf For Next While WEnd Return Local Global Dim
AWK|.awk|#||BEGIN END function if else while for do in next exit print printf getline delete return
BASIC|.bas .vb .vbs|'||Dim As Sub Function End If Then Else ElseIf For Next While Do Loop Select Case Return Class Module Public Private Integer String Boolean New Imports
CMake|.cmake cmakelists.txt|#||add_executable add_library add_subdirectory cmake_minimum_required project set if else elseif endif foreach endforeach function endfunction include find_package target_link_libraries
COBOL|.cob .cbl|*>||IDENTIFICATION DIVISION PROGRAM-ID DATA PROCEDURE SECTION MOVE ADD SUBTRACT PERFORM IF ELSE END-IF DISPLAY ACCEPT STOP RUN PIC
CoffeeScript|.coffee|#|### ###|class extends if else unless for while until return new this true false null yes no
D|.d|//|/* */|auto bool break byte case class const continue default do double else enum float for foreach if import int interface module new return static struct switch this void while
Dart|.dart|//|/* */|abstract as assert async await break case catch class const continue default do else enum extends final finally for get if implements import in is late new null required return set static super switch this throw try var void while with yield true false
Diff|.diff .patch|||
Dockerfile|.dockerfile dockerfile|#||FROM RUN CMD LABEL EXPOSE ENV ADD COPY ENTRYPOINT VOLUME USER WORKDIR ARG ONBUILD STOPSIGNAL HEALTHCHECK SHELL AS
Elixir|.ex .exs|#||def defp defmodule do end if else unless case cond fn use import alias require true false nil when with
Erlang|.erl .hrl|%||after begin case catch cond end fun if let of receive try when module export import
F#|.fs .fsx|//|(* *)|let rec in if then else match with type module open fun function for while do done yield return async use member
Forth|.fth .4th|\||if else then do loop begin until while repeat variable constant
Fortran|.f .f90 .f95|!||program module subroutine function end if then else do while integer real complex logical character implicit none call return use contains
GDScript|.gd|#||func var const extends class_name if elif else for while match return signal export onready self true false null
Gettext|.po .pot|#||msgid msgstr msgctxt msgid_plural
GraphQL|.graphql .gql|#||query mutation subscription type interface union enum input scalar schema fragment on extend implements directive
Groovy|.groovy .gradle|//|/* */|def class interface if else for while return new import package static void true false null as in
Haskell|.hs|--|{- -}|case class data default deriving do else if import in infix instance let module newtype of then type where
HCL|.tf .hcl .tfvars|#|/* */|resource variable output module provider data locals terraform for_each count true false null
Inno Setup|.iss|;||Source DestDir Flags Name Filename Root Subkey ValueType ValueName ValueData Tasks Description
Julia|.jl|#|#= =#|function end if elseif else for while return struct mutable module using import export const let begin true false nothing
LaTeX|.tex .sty|%||
Lisp|.lisp .lsp .el .clj .cljs|;||defun defvar defparameter defmacro defn def let lambda if cond when unless loop progn setq fn ns require
Lua|.lua|--|--[[ ]]|and break do else elseif end false for function goto if in local nil not or repeat return then true until while
Makefile|.mk makefile gnumakefile|#||ifeq ifneq ifdef ifndef else endif include define endef export override
MATLAB|.matlab .mlx|%|%{ %}|function end if elseif else for while switch case otherwise return break continue global persistent
Nim|.nim|#|#[ ]#|proc func var let const type if elif else for while case of return import from object ref discard
NSIS|.nsi .nsh|;|/* */|Section SectionEnd Function FunctionEnd SetOutPath File WriteRegStr Delete RMDir Call Return
Objective-C|.m .mm|//|/* */|@interface @implementation @end @property @selector if else for while return self super nil YES NO id void int
OCaml|.ml .mli||(* *)|let rec in if then else match with type module open fun function for while do done begin end
Pascal|.pas .pp .dpr|//|{ }|begin end var const type procedure function program unit uses interface implementation if then else for to downto do while repeat until case of record class
Perl|.pl .pm|#||my our local sub use package require if elsif else unless for foreach while until return last next die print
PostScript|.ps .eps|%||def dup exch pop add sub moveto lineto stroke fill showpage
Properties|.properties .env|#||
Protocol Buffers|.proto|//|/* */|syntax package import message enum service rpc returns repeated optional required oneof map string int32 int64 bool bytes
R|.r .rmd|#||function if else for while repeat break next return TRUE FALSE NULL NA library require
Registry|.reg|;||HKEY_LOCAL_MACHINE HKEY_CURRENT_USER HKEY_CLASSES_ROOT dword hex
Scala|.scala .sc|//|/* */|abstract case catch class def do else extends final for forSome if implicit import lazy match new null object override package private return sealed super this throw trait try type val var while with yield true false
Smalltalk|.st||" "|self super nil true false thisContext
Solidity|.sol|//|/* */|pragma contract library interface function modifier event struct enum mapping address uint int bool string public private external internal view pure payable returns require emit
Svelte and Vue|.svelte .vue|//|<!-- -->|import export default const let if each await then template script style props data methods computed
Tcl|.tcl .tk|#||proc set if else elseif for foreach while switch return global upvar uplevel expr puts
Verilog|.v .sv|//|/* */|module endmodule input output inout wire reg logic assign always begin end if else case endcase for parameter posedge negedge
VHDL|.vhd .vhdl|--||library use entity architecture begin end process signal port map if then else elsif case when is of in out
Zig|.zig|//||const var fn pub return if else while for switch struct enum union try catch defer errdefer comptime
"""


def parse_table(text=TABLE):
    out = {}
    for row in text.strip().split("\n"):
        parts = (row.split("|") + [""] * 5)[:5]
        name, endings, line, block, words = parts
        if name == "Forth":             # its comment sign is the separator
            line, block, words = "\\", "", row.split("||", 1)[1]
        out[name] = {"ext": endings.split(), "line": line or None,
                     "block": tuple(block.split()) or None,
                     "kw": words.split()}
    return out


def install(definition, name, defs, extensions, comments, cache):
    block = definition.get("block")
    defs[name] = {"kw": list(definition.get("kw", [])),
                  "line": definition.get("line") or None,
                  "block": tuple(block) if block and len(block) == 2 else None}
    for ending in definition.get("ext", []):
        extensions[ending.lower()] = name
    if definition.get("line"):
        comments[name] = definition["line"]
    cache.pop(name, None)


class LanguageFeatures:
    def setup_languages(self, path, defs, extensions, comments, cache):
        self._lang_tables = (defs, extensions, comments, cache)
        self._lang_file = path
        for name, definition in parse_table().items():
            install(definition, name, *self._lang_tables)
        for name, definition in self.user_languages().items():
            try:
                install(definition, name, *self._lang_tables)
            except (TypeError, AttributeError):
                pass

    def user_languages(self):
        try:
            data = json.loads(self._lang_file.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def fill_language_menu(self, menu):
        """Common ones on top, the rest grouped by first letter."""
        menu.delete(0, tk.END)
        defs = self._lang_tables[0]
        names = sorted(set(defs) | {"HTML", "XML", "Markdown"},
                       key=str.lower)

        def add(target, name):
            target.add_radiobutton(
                label=name, variable=self.lang_var, value=name,
                command=lambda: self.set_language(self.lang_var.get()))
        add(menu, "Plain Text")
        groups = {}
        for name in names:
            groups.setdefault(name[0].upper(), []).append(name)
        for letter in sorted(groups):
            sub = tk.Menu(menu, tearoff=0)
            for name in groups[letter]:
                add(sub, name)
            menu.add_cascade(label=letter, menu=sub)
        menu.add_separator()
        menu.add_command(label="Define Your Language...",
                         command=self.define_language)

    def save_language(self, name, definition):
        data = self.user_languages()
        if definition is None:
            data.pop(name, None)
        else:
            data[name] = definition
        self._lang_file.parent.mkdir(parents=True, exist_ok=True)
        self._lang_file.write_text(json.dumps(data, indent=1),
                                   encoding="utf-8")
        if definition is not None:
            install(definition, name, *self._lang_tables)
        self.fill_language_menu(self.lang_menu)
        for pane in self.all_views():
            pane.schedule_highlight()

    def define_language(self):
        win, c = self._tool_window("Define Your Language", "560x430")
        font = (self.ui_font, 10)
        form = tk.Frame(win, bg=c["panel"])
        form.pack(fill=tk.BOTH, expand=True)
        form.columnconfigure(1, weight=1)
        fields = {}
        for row, (key, label) in enumerate((
                ("name", "Name"), ("ext", "File endings (.abc .xyz)"),
                ("line", "Line comment"), ("open", "Block comment start"),
                ("close", "Block comment end"))):
            tk.Label(form, text=label, bg=c["panel"], fg=c["muted"],
                     font=font).grid(row=row, column=0, sticky="w",
                                     padx=(0, 10))
            fields[key] = tk.StringVar()
            entry(form, fields[key], c, font).grid(row=row, column=1,
                                                   sticky="we", pady=2)
        tk.Label(form, text="Keywords", bg=c["panel"], fg=c["muted"],
                 font=font).grid(row=5, column=0, sticky="nw", pady=4)
        words = tk.Text(form, height=7, wrap="word", bg=c["editor_bg"],
                        fg=c["editor_fg"], insertbackground=c["editor_fg"],
                        font=(self.mono_font, 10), relief=tk.SOLID, bd=1)
        words.grid(row=5, column=1, sticky="nsew", pady=4)

        def load(name):
            d = self.user_languages().get(name, {})
            block = d.get("block") or ("", "")
            for key, value in (("name", name), ("ext", " ".join(d.get("ext", []))),
                               ("line", d.get("line") or ""),
                               ("open", block[0]), ("close", block[1])):
                fields[key].set(value)
            words.delete("1.0", "end")
            words.insert("1.0", " ".join(d.get("kw", [])))

        def save():
            name = fields["name"].get().strip()
            if not name:
                messagebox.showwarning("Language", "Give it a name.",
                                       parent=win)
                return
            opening = fields["open"].get().strip()
            closing = fields["close"].get().strip()
            self.save_language(name, {
                "ext": [e if e.startswith(".") else "." + e
                        for e in fields["ext"].get().split()],
                "line": fields["line"].get().strip() or None,
                "block": [opening, closing] if opening and closing else None,
                "kw": words.get("1.0", "end").split()})
            if self.active:
                self.set_language(name)
                self.lang_var.set(name)
            win.destroy()

        buttons = tk.Frame(win, bg=c["panel"])
        buttons.pack(fill=tk.X, pady=(10, 0))
        PillButton(buttons, "Save", save, font, c, "accent", "panel",
                   padx=18).pack(side=tk.RIGHT)
        mine = sorted(self.user_languages())
        if mine:
            menu = tk.Menu(win, tearoff=0)
            for name in mine:
                menu.add_command(label=name, command=lambda n=name: load(n))
            PillButton(buttons, "Edit Saved \u25be",
                       lambda: menu.tk_popup(win.winfo_pointerx(),
                                             win.winfo_pointery()),
                       font, c, "soft", "panel").pack(side=tk.LEFT)
        win.fields, win.words, win.save = fields, words, save
        return win
