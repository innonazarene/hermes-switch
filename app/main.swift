import Cocoa

let home = FileManager.default.homeDirectoryForCurrentUser.path
let switchSh = home + "/.hermes/scripts/switch.sh"
let stateFile = home + "/.hermes/master_switch.json"
let logFile = home + "/.hermes/logs/switch.log"

func run(_ args: [String]) -> String {
    let p = Process(); p.executableURL = URL(fileURLWithPath: "/bin/bash"); p.arguments = [switchSh] + args
    let pipe = Pipe(); p.standardOutput = pipe; p.standardError = pipe
    do { try p.run() } catch { return "" }
    let d = pipe.fileHandleForReading.readDataToEndOfFile(); p.waitUntilExit()
    return String(data: d, encoding: .utf8) ?? ""
}

func dot(_ c: NSColor) -> NSImage {
    let img = NSImage(size: NSSize(width: 14, height: 14), flipped: false) { r in
        c.setFill(); NSBezierPath(ovalIn: r.insetBy(dx: 2, dy: 2)).fill(); return true }
    img.isTemplate = false; return img
}

class AppDelegate: NSObject, NSApplicationDelegate, NSMenuDelegate {
    let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
    let menu = NSMenu()
    var busy = false
    var status: [String: Any] = [:]
    var timer: Timer?

    func applicationDidFinishLaunching(_ n: Notification) {
        menu.delegate = self; item.menu = menu
        refresh()
        timer = Timer.scheduledTimer(withTimeInterval: 15, repeats: true) { [weak self] _ in self?.refresh() }
    }

    func isOn() -> Bool {
        guard let d = FileManager.default.contents(atPath: stateFile),
              let j = try? JSONSerialization.jsonObject(with: d) as? [String: Any] else { return true }
        return (j["on"] as? Bool) ?? true
    }

    func refresh() {
        DispatchQueue.global().async {
            let out = run(["status", "--json"])
            let j = (try? JSONSerialization.jsonObject(with: Data(out.utf8))) as? [String: Any] ?? [:]
            DispatchQueue.main.async { self.status = j; self.paint() }
        }
    }

    func paint() {
        let on = (status["on"] as? Bool) ?? isOn()
        item.button?.image = dot(busy ? .systemYellow : (on ? .systemGreen : .systemRed))
        item.button?.toolTip = "Hermes Switch: " + (on ? "ON" : "OFF")
    }

    func menuNeedsUpdate(_ m: NSMenu) {
        m.removeAllItems()
        let on = (status["on"] as? Bool) ?? isOn()
        let since = (status["changed_at"] as? String) ?? "—"
        let paused = (status["paused_jobs"] as? [Any])?.count ?? 0
        let frozen = (status["frozen"] as? [[String: Any]]) ?? []
        let running = (status["workflow_processes"] as? [[String: Any]]) ?? []
        let agents = (status["unloaded_agents"] as? [String]) ?? []
        let catchup = (status["catchup"] as? [Any])?.count ?? 0
        func info(_ s: String) { let i = NSMenuItem(title: s, action: nil, keyEquivalent: ""); i.isEnabled = false; m.addItem(i) }
        info(busy ? "Working…" : (on ? "🟢 Hermes is ON" : "🔴 Hermes is OFF") + "  since \(since.prefix(16).replacingOccurrences(of: "T", with: " "))")
        if on {
            info("Workflow processes running: \(running.count)")
            if catchup > 0 { info("Catch-up runs queued: \(catchup)") }
        } else {
            info("Cron jobs paused: \(paused)   Frozen processes: \(frozen.count)")
            if !agents.isEmpty { info("LaunchAgents unloaded: \(agents.joined(separator: ", "))") }
        }
        let list = on ? running : frozen
        if !list.isEmpty {
            let sub = NSMenu()
            for p in list.prefix(60) {
                let pid = p["pid"].map { "\($0)" } ?? "?"
                let st = (p["stat"] as? String).map { " [\($0)]" } ?? ""
                let cmd = (p["cmd"] as? String) ?? ""
                let i = NSMenuItem(title: "\(pid)\(st)  \(cmd.prefix(90))", action: nil, keyEquivalent: ""); i.isEnabled = false
                sub.addItem(i)
            }
            let s = NSMenuItem(title: on ? "Discovered processes" : "Frozen processes", action: nil, keyEquivalent: "")
            s.submenu = sub; m.addItem(s)
        }
        m.addItem(.separator())
        let t = NSMenuItem(title: on ? "Turn OFF (pause everything)" : "Turn ON (resume + catch up)", action: #selector(toggle), keyEquivalent: "t")
        t.target = self; t.isEnabled = !busy; m.addItem(t)
        let l = NSMenuItem(title: "Open log", action: #selector(openLog), keyEquivalent: "l"); l.target = self; m.addItem(l)
        let r = NSMenuItem(title: "Refresh", action: #selector(refreshNow), keyEquivalent: "r"); r.target = self; m.addItem(r)
        m.addItem(.separator())
        let q = NSMenuItem(title: "Quit Hermes Switch", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q"); m.addItem(q)
    }

    @objc func refreshNow() { refresh() }
    @objc func openLog() {
        if !FileManager.default.fileExists(atPath: logFile) { FileManager.default.createFile(atPath: logFile, contents: nil) }
        NSWorkspace.shared.open(URL(fileURLWithPath: logFile))
    }
    @objc func toggle() {
        busy = true; paint()
        let arg = isOn() ? "off" : "on"
        DispatchQueue.global().async {
            _ = run([arg])
            DispatchQueue.main.async { self.busy = false; self.refresh() }
        }
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.accessory)
app.run()
