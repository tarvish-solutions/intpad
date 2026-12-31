"""Editing files with very long lines without lag.

Tk lays out a whole line on every keystroke, so one line of a few MB takes
seconds per key. Such a line is kept in the editor as short pieces, joined by
a break that only exists on screen: a marker character and a newline.

The text widget's own command is wrapped, so that everything which reads or
copies text (saving included) gets it without the breaks, positions counted
from the start of the file skip them, and a delete never leaves half of one.
"""
MARK = "\ue000"         # private-use character, never shown
LIMIT = 20_000          # a file with a longer line is split
PIECE = 2_000           # characters in one piece

_TCL = r"""
namespace eval ::longline {
    variable mark [format %c 0xE000]
    variable brk "$mark\n"
    variable piece %PIECE%
    variable cache
    variable replaying 0
}
# where the breaks are: {offsets in the real text} {widget lines they end}
proc ::longline::breaks {orig} {
    variable cache
    variable brk
    if {![info exists cache($orig)]} {
        set raw [$orig get 1.0 end-1c]
        set offsets {}
        set lines {}
        set from 0
        set line 1
        set seen 0
        while {[set at [string first $brk $raw $from]] >= 0} {
            incr line [regexp -all {\n} [string range $raw $seen [expr {$at - 1}]]]
            lappend offsets [expr {$at - 2 * [llength $offsets]}]
            lappend lines $line
            incr line
            set seen [expr {$at + 2}]
            set from $seen
        }
        set cache($orig) [list $offsets $lines]
    }
    return $cache($orig)
}
# "1.0 + N chars", counted without the breaks
proc ::longline::place {orig index} {
    if {![regexp {^1\.0 ?\+ ?(\d+) ?c(?:hars)?$} $index -> n]} {
        return $index
    }
    set offsets [lindex [breaks $orig] 0]
    set k [expr {[lsearch -integer -bisect $offsets $n] + 1}]
    return "1.0 + [expr {$n + 2 * $k}] chars"
}
proc ::longline::split_up {chars} {
    variable piece
    variable brk
    set out {}
    foreach line [split $chars \n] {
        set length [string length $line]
        if {$length > $piece} {
            set parts {}
            for {set i 0} {$i < $length} {incr i $piece} {
                lappend parts [string range $line $i [expr {$i + $piece - 1}]]
            }
            set line [join $parts $brk]
        }
        lappend out $line
    }
    return [join $out \n]
}
proc ::longline::halfway {orig at} {
    variable mark
    expr {[$orig get $at] eq "\n" && [$orig compare $at > 1.0]
          && [$orig get "$at - 1 chars"] eq $mark}
}
proc ::longline::remove {orig first {last {}}} {
    variable brk
    set i1 [$orig index $first]
    # not expr: it would read the position "2.130" as the number 2.13
    if {$last eq {}} { set last "$i1 + 1 chars" }
    set i2 [$orig index $last]
    if {[$orig compare $i1 >= $i2]} return
    set cursor [$orig index insert]
    set back [$orig compare $cursor == $i2]
    if {[halfway $orig $i1]} { set i1 [$orig index "$i1 - 1 chars"] }
    if {[halfway $orig $i2]} { set i2 [$orig index "$i2 + 1 chars"] }
    if {[$orig get $i1 $i2] eq $brk} {
        # only a break was aimed at: take the real character next to it
        if {$back} {
            set i1 [$orig index "$i1 - 1 chars"]
        } else {
            set i2 [$orig index "$i2 + 1 chars"]
        }
    }
    $orig delete $i1 $i2
}
proc ::longline::call {orig args} {
    variable cache
    variable brk
    variable mark
    variable replaying
    # Tk undoes and redoes by calling the widget again: those steps are
    # already exact, so they must go through untouched
    if {$replaying} {
        array unset cache
        return [$orig {*}$args]
    }
    set op [lindex $args 0]
    # which arguments are positions
    if {$op eq "insert"} {
        lset args 1 [place $orig [lindex $args 1]]
    } elseif {$op ne "search"} {
        for {set i 1} {$i < [llength $args]} {incr i} {
            lset args $i [place $orig [lindex $args $i]]
        }
    }
    switch -- $op {
        get {
            return [string map [list $brk {} $mark {}] [$orig {*}$args]]
        }
        insert {
            set at [$orig index [lindex $args 1]]
            if {[halfway $orig $at]} { set at [$orig index "$at - 1 chars"] }
            lset args 1 $at
            for {set i 2} {$i < [llength $args]} {incr i 2} {
                lset args $i [split_up [lindex $args $i]]
            }
            array unset cache
            return [$orig {*}$args]
        }
        delete {
            array unset cache
            if {[llength $args] <= 3} {
                return [remove $orig {*}[lrange $args 1 end]]
            }
            return [$orig {*}$args]
        }
        replace {
            array unset cache
            set from [$orig index [lindex $args 1]]
            remove $orig $from [lindex $args 2]
            return [call $orig insert $from {*}[lrange $args 3 end]]
        }
        edit {
            if {[lindex $args 1] ni {undo redo}} {
                return [$orig {*}$args]
            }
            array unset cache
            set replaying 1
            set code [catch {$orig {*}$args} result options]
            set replaying 0
            array unset cache
            return -options $options $result
        }
        default {
            return [$orig {*}$args]
        }
    }
}
proc ::longline::install {w} {
    rename $w ::longline::real$w
    interp alias {} $w {} ::longline::call ::longline::real$w
}
proc ::longline::forget {w} {
    catch { interp alias {} $w {} }
    catch { rename ::longline::real$w {} }
}
""".replace("%PIECE%", str(PIECE))


def wanted(text):
    """Is there a line long enough to split (and no marker of its own)?"""
    if len(text) <= LIMIT or MARK in text:
        return False
    start = 0
    while True:
        end = text.find("\n", start)
        if end < 0:
            return len(text) - start > LIMIT
        if end - start > LIMIT:
            return True
        start = end + 1


def install(widget):
    """Split long lines in this text widget from now on."""
    if getattr(widget, "soft", False):
        return
    if not widget.tk.call("info", "commands", "::longline::install"):
        widget.tk.eval(_TCL)
    widget.tk.call("::longline::install", widget._w)
    widget.soft = True
    widget.bind("<Destroy>", lambda e: widget.tk.call(
        "::longline::forget", widget._w), add="+")


def break_lines(widget):
    """Widget line numbers that do not end a real line, in order."""
    found = widget.tk.call("::longline::breaks", "::longline::real" + widget._w)
    return [int(n) for n in widget.tk.splitlist(widget.tk.splitlist(found)[1])]


def real_position(widget, index="insert"):
    """(line, column) as they are in the file, both counted like Tk's."""
    row, col = map(int, widget.index(index).split("."))
    breaks = set(break_lines(widget))
    while row - 1 in breaks:
        row -= 1
        col += int(widget.index(f"{row}.end").split(".")[1]) - 1
    return row - sum(1 for b in breaks if b < row), col


def widget_line(widget, line):
    """The widget line on which the file's line number `line` starts."""
    for b in break_lines(widget):
        if b < line:
            line += 1
        else:
            break
    return line
