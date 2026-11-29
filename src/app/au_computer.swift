import Foundation
import CoreGraphics
import AppKit

func printUsage() {
    print("""
    AU Computer Controller — Native macOS CoreGraphics GUI Automation
    Usage:
      au-computer click <x> <y> [left|right|double]
      au-computer move <x> <y>
      au-computer drag <x1> <y1> <x2> <y2>
      au-computer type <text>
      au-computer key <keyname> [command] [control] [option] [shift]
      au-computer pos
      au-computer size
    """)
}

guard CommandLine.arguments.count > 1 else {
    printUsage()
    exit(1)
}

let action = CommandLine.arguments[1].lowercased()

switch action {
case "pos":
    if let event = CGEvent(source: nil) {
        let loc = event.location
        print("\(Int(loc.x)),\(Int(loc.y))")
    } else {
        print("0,0")
    }

case "size":
    if let screen = NSScreen.main {
        let frame = screen.frame
        print("\(Int(frame.width)),\(Int(frame.height))")
    } else {
        print("1920,1080")
    }

case "move":
    guard CommandLine.arguments.count >= 4,
          let x = Double(CommandLine.arguments[2]),
          let y = Double(CommandLine.arguments[3]) else {
        fputs("Error: Invalid coordinates for move\n", stderr)
        exit(1)
    }
    let pt = CGPoint(x: x, y: y)
    CGDisplayMoveCursorToPoint(CGMainDisplayID(), pt)
    if let moveEvt = CGEvent(mouseEventSource: nil, mouseType: .mouseMoved, mouseCursorPosition: pt, mouseButton: .left) {
        moveEvt.post(tap: .cghidEventTap)
    }
    print("Moved cursor to \(Int(x)), \(Int(y))")

case "click":
    guard CommandLine.arguments.count >= 4,
          let x = Double(CommandLine.arguments[2]),
          let y = Double(CommandLine.arguments[3]) else {
        fputs("Error: Invalid coordinates for click\n", stderr)
        exit(1)
    }
    let btnType = CommandLine.arguments.count >= 5 ? CommandLine.arguments[4].lowercased() : "left"
    let pt = CGPoint(x: x, y: y)
    CGDisplayMoveCursorToPoint(CGMainDisplayID(), pt)
    usleep(20000) // 20ms settle

    if btnType == "right" {
        let down = CGEvent(mouseEventSource: nil, mouseType: .rightMouseDown, mouseCursorPosition: pt, mouseButton: .right)
        let up = CGEvent(mouseEventSource: nil, mouseType: .rightMouseUp, mouseCursorPosition: pt, mouseButton: .right)
        down?.post(tap: .cghidEventTap)
        usleep(30000)
        up?.post(tap: .cghidEventTap)
        print("Right clicked at \(Int(x)), \(Int(y))")
    } else if btnType == "double" {
        let down = CGEvent(mouseEventSource: nil, mouseType: .leftMouseDown, mouseCursorPosition: pt, mouseButton: .left)
        let up = CGEvent(mouseEventSource: nil, mouseType: .leftMouseUp, mouseCursorPosition: pt, mouseButton: .left)
        down?.setIntegerValueField(.mouseEventClickState, value: 1)
        down?.post(tap: .cghidEventTap)
        usleep(30000)
        up?.post(tap: .cghidEventTap)
        usleep(40000)
        let down2 = CGEvent(mouseEventSource: nil, mouseType: .leftMouseDown, mouseCursorPosition: pt, mouseButton: .left)
        let up2 = CGEvent(mouseEventSource: nil, mouseType: .leftMouseUp, mouseCursorPosition: pt, mouseButton: .left)
        down2?.setIntegerValueField(.mouseEventClickState, value: 2)
        down2?.post(tap: .cghidEventTap)
        usleep(30000)
        up2?.post(tap: .cghidEventTap)
        print("Double clicked at \(Int(x)), \(Int(y))")
    } else {
        let down = CGEvent(mouseEventSource: nil, mouseType: .leftMouseDown, mouseCursorPosition: pt, mouseButton: .left)
        let up = CGEvent(mouseEventSource: nil, mouseType: .leftMouseUp, mouseCursorPosition: pt, mouseButton: .left)
        down?.setIntegerValueField(.mouseEventClickState, value: 1)
        down?.post(tap: .cghidEventTap)
        usleep(30000)
        up?.post(tap: .cghidEventTap)
        print("Clicked at \(Int(x)), \(Int(y))")
    }

case "drag":
    guard CommandLine.arguments.count >= 6,
          let x1 = Double(CommandLine.arguments[2]),
          let y1 = Double(CommandLine.arguments[3]),
          let x2 = Double(CommandLine.arguments[4]),
          let y2 = Double(CommandLine.arguments[5]) else {
        fputs("Error: Invalid coordinates for drag\n", stderr)
        exit(1)
    }
    let startPt = CGPoint(x: x1, y: y1)
    let endPt = CGPoint(x: x2, y: y2)
    CGDisplayMoveCursorToPoint(CGMainDisplayID(), startPt)
    usleep(20000)
    let down = CGEvent(mouseEventSource: nil, mouseType: .leftMouseDown, mouseCursorPosition: startPt, mouseButton: .left)
    down?.post(tap: .cghidEventTap)
    usleep(40000)

    let steps = 15
    for i in 1...steps {
        let curX = x1 + (x2 - x1) * (Double(i) / Double(steps))
        let curY = y1 + (y2 - y1) * (Double(i) / Double(steps))
        let curPt = CGPoint(x: curX, y: curY)
        let dragEvt = CGEvent(mouseEventSource: nil, mouseType: .leftMouseDragged, mouseCursorPosition: curPt, mouseButton: .left)
        dragEvt?.post(tap: .cghidEventTap)
        usleep(10000)
    }

    let up = CGEvent(mouseEventSource: nil, mouseType: .leftMouseUp, mouseCursorPosition: endPt, mouseButton: .left)
    up?.post(tap: .cghidEventTap)
    print("Dragged from \(Int(x1)),\(Int(y1)) to \(Int(x2)),\(Int(y2))")

case "type":
    guard CommandLine.arguments.count >= 3 else {
        fputs("Error: Text required for type\n", stderr)
        exit(1)
    }
    let text = CommandLine.arguments[2]
    for char in text {
        let str = String(char)
        var utf16Chars = Array(str.utf16)
        if let down = CGEvent(keyboardEventSource: nil, virtualKey: 0, keyDown: true),
           let up = CGEvent(keyboardEventSource: nil, virtualKey: 0, keyDown: false) {
            down.keyboardSetUnicodeString(stringLength: utf16Chars.count, unicodeString: &utf16Chars)
            up.keyboardSetUnicodeString(stringLength: utf16Chars.count, unicodeString: &utf16Chars)
            down.post(tap: .cghidEventTap)
            usleep(8000)
            up.post(tap: .cghidEventTap)
            usleep(8000)
        }
    }
    print("Typed \(text.count) characters")

case "key":
    guard CommandLine.arguments.count >= 3 else {
        fputs("Error: Key name required\n", stderr)
        exit(1)
    }
    let keyName = CommandLine.arguments[2].lowercased()
    var flags: CGEventFlags = []

    if CommandLine.arguments.count > 3 {
        for i in 3..<CommandLine.arguments.count {
            let mod = CommandLine.arguments[i].lowercased()
            if mod.contains("cmd") || mod.contains("command") { flags.insert(.maskCommand) }
            if mod.contains("ctrl") || mod.contains("control") { flags.insert(.maskControl) }
            if mod.contains("opt") || mod.contains("alt") || mod.contains("option") { flags.insert(.maskAlternate) }
            if mod.contains("shift") { flags.insert(.maskShift) }
        }
    }

    let keyCodes: [String: CGKeyCode] = [
        "return": 36, "enter": 36, "tab": 48, "space": 49, "delete": 51, "backspace": 51,
        "escape": 53, "esc": 53, "command": 55, "shift": 56, "capslock": 57,
        "option": 58, "control": 59, "up": 126, "down": 125, "left": 123, "right": 124,
        "a": 0, "s": 1, "d": 2, "f": 3, "h": 4, "g": 5, "z": 6, "x": 7, "c": 8, "v": 9,
        "b": 11, "q": 12, "w": 13, "e": 14, "r": 15, "y": 16, "t": 17, "1": 18, "2": 19,
        "3": 20, "4": 21, "6": 22, "5": 23, "equal": 24, "9": 25, "7": 26, "minus": 27,
        "8": 28, "0": 29, "o": 31, "u": 32, "i": 34, "p": 35, "l": 37, "j": 38, "k": 40,
        "m": 46, "n": 45
    ]

    guard let code = keyCodes[keyName] else {
        fputs("Error: Unknown key name '\(keyName)'\n", stderr)
        exit(1)
    }

    let down = CGEvent(keyboardEventSource: nil, virtualKey: code, keyDown: true)
    let up = CGEvent(keyboardEventSource: nil, virtualKey: code, keyDown: false)
    if !flags.isEmpty {
        down?.flags = flags
        up?.flags = flags
    }
    down?.post(tap: .cghidEventTap)
    usleep(25000)
    up?.post(tap: .cghidEventTap)
    print("Pressed key '\(keyName)' with flags: \(flags)")

default:
    printUsage()
    exit(1)
}
