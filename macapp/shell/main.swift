// Tessera.app shell: a native window around the unchanged local Tessera server.
//
// It starts `Resources/python/bin/python3.14 -I -B Resources/app/launch.py` as a child process with a
// fresh per-launch secret in TESSERA_TOKEN, waits until that child is listening on its port and
// GET /api/capabilities (sent with X-Tessera-Token) reports {"app": "Tessera", "install": "app"} with
// "proof" = sha256("tessera-proof:" + token), then loads /?token=<token> in a WKWebView. The server
// swaps that for a session cookie and redirects to /. The shell also exposes window.tesseraNative to
// the page (see bridgeScript) and calls window.tesseraEditor for its menus.
//
// Build: macapp/shell/build.sh [--dev] <arm64|x86_64> <out-binary>
//
// Development overrides, compiled in only with --dev (-D TESSERA_DEV); release builds ignore them:
//   TESSERA_SHELL_PYTHON      python interpreter to run instead of Resources/python/bin/python3.14
//   TESSERA_SHELL_APPDIR      folder holding launch.py and server.py instead of Resources/app
//   TESSERA_SHELL_HELPERS     folder put first on the server's PATH instead of Contents/Helpers
//   TESSERA_SHELL_HOME        data folder instead of ~/Library/Application Support/Tessera
//   TESSERA_SHELL_LOGDIR      log folder instead of ~/Library/Logs/Tessera
//   TESSERA_SHELL_PREFS_FILE  plist used instead of UserDefaults
//   TESSERA_SHELL_EPHEMERAL=1 non-persistent web data store (nothing written to ~/Library/WebKit)
//   TESSERA_SHELL_INSPECTABLE=1 allow Safari's Web Inspector
//   TESSERA_SHELL_SELFTEST=<dir>  after the editor loads, write <dir>/selftest.json and
//                             <dir>/snapshot.png; with TESSERA_SHELL_SELFTEST_QUIT=1, quit afterwards
//   TESSERA_SHELL_SELFTEST_PROBES=<path>|<path>  the self-test also records openFile(path) for each

import AppKit
import CryptoKit
import Darwin
import Security
import ServiceManagement
import UniformTypeIdentifiers
import WebKit

let gitHubURL = URL(string: "https://github.com/AdityaSeth777/Tessera")!
let preferredPort = 5180
let startupTimeout: TimeInterval = 30
let tokenHeader = "X-Tessera-Token"

func env(_ key: String) -> String? {
    guard let v = ProcessInfo.processInfo.environment[key], !v.isEmpty else { return nil }
    return v
}

/// A TESSERA_SHELL_* development override. Always nil in release builds, so nothing in the
/// launch environment (`launchctl setenv`, `open --env`) can redirect the shipped app.
func devEnv(_ key: String) -> String? {
    #if TESSERA_DEV
    return env(key)
    #else
    return nil
    #endif
}

func fileURL(_ path: String) -> URL {
    URL(fileURLWithPath: (path as NSString).expandingTildeInPath)
}

/// Absolute path with symlinks resolved, so prefix checks can't be fooled by `..` or links.
func canonicalPath(_ path: String) -> String {
    fileURL(path).standardizedFileURL.resolvingSymlinksInPath().path
}

func isInside(_ path: String, _ root: String) -> Bool {
    path == root || path.hasPrefix(root.hasSuffix("/") ? root : root + "/")
}

/// The home folder the server child sees (it inherits HOME), for its default export folder.
func homeDirectory() -> String {
    env("HOME") ?? NSHomeDirectory()
}

/// Folders too broad to trust as "the export folder": opening or revealing anything inside them
/// would no longer mean "Tessera's own exports". Subfolders of these are fine.
func isBroadRoot(_ canonical: String) -> Bool {
    let home = homeDirectory()
    let broad = ["/", home, "/Users", "/Volumes", "/System", "/Library", home + "/Library", "/Applications",
                 home + "/Applications", "/private", "/private/var", "/private/tmp", "/private/etc", "/tmp", "/var",
                 "/etc", "/usr", "/bin", "/sbin", "/opt", "/cores", "/dev", "/Network"]
    if broad.contains(where: { canonicalPath($0) == canonical }) { return true }
    return FileManager.default.fileExists(atPath: canonical) && NSWorkspace.shared.isFilePackage(atPath: canonical)
}

/// 32 random bytes as unpadded base64url: the per-launch secret shared with the server child.
func makeToken() -> String? {
    var bytes = [UInt8](repeating: 0, count: 32)
    guard SecRandomCopyBytes(kSecRandomDefault, bytes.count, &bytes) == errSecSuccess else { return nil }
    return Data(bytes).base64EncodedString()
        .replacingOccurrences(of: "+", with: "-")
        .replacingOccurrences(of: "/", with: "_")
        .replacingOccurrences(of: "=", with: "")
}

/// What /api/capabilities must report as "proof" for a server that knows `token`.
func proofFor(_ token: String) -> String {
    SHA256.hash(data: Data("tessera-proof:\(token)".utf8)).map { String(format: "%02x", $0) }.joined()
}

/// True when process `pid` itself holds a listening TCP socket on `port`. Checked before the shell
/// sends its token anywhere, so a process that grabbed the port between choosePort() and the
/// child's bind never sees the token (the child then fails to bind and exits).
func processListens(_ pid: pid_t, on port: Int) -> Bool {
    let size = proc_pidinfo(pid, PROC_PIDLISTFDS, 0, nil, 0)
    guard size > 0 else { return false }
    let stride = MemoryLayout<proc_fdinfo>.stride
    var fds = [proc_fdinfo](repeating: proc_fdinfo(), count: Int(size) / stride + 16)
    let got = fds.withUnsafeMutableBytes { proc_pidinfo(pid, PROC_PIDLISTFDS, 0, $0.baseAddress, Int32($0.count)) }
    guard got > 0 else { return false }
    for fd in fds.prefix(Int(got) / stride) where fd.proc_fdtype == UInt32(PROX_FDTYPE_SOCKET) {
        var info = socket_fdinfo()
        let want = Int32(MemoryLayout<socket_fdinfo>.size)
        guard proc_pidfdinfo(pid, fd.proc_fd, PROC_PIDFDSOCKETINFO, &info, want) == want,
              info.psi.soi_kind == SOCKINFO_TCP else { continue }
        let tcp = info.psi.soi_proto.pri_tcp
        let lport = Int(UInt16(bigEndian: UInt16(truncatingIfNeeded: tcp.tcpsi_ini.insi_lport)))
        if lport == port && tcp.tcpsi_state == TSI_S_LISTEN { return true }
    }
    return false
}

// MARK: - Layout

struct Layout {
    let isAppBundle: Bool
    let bundlePath: String
    let python: URL
    let appDir: URL
    let helpers: URL
    let licenses: URL
    let dataDir: URL
    let logFile: URL
    let version: String

    var launchScript: URL { appDir.appendingPathComponent("launch.py") }

    static func resolve() -> Layout {
        let bundle = Bundle.main
        let resources = bundle.resourceURL ?? bundle.bundleURL
        let home = NSHomeDirectory()
        let logDir = devEnv("TESSERA_SHELL_LOGDIR").map(fileURL)
            ?? fileURL(home).appendingPathComponent("Library/Logs/Tessera")
        return Layout(
            isAppBundle: bundle.bundleURL.pathExtension == "app",
            bundlePath: bundle.bundleURL.path,
            python: devEnv("TESSERA_SHELL_PYTHON").map(fileURL) ?? resources.appendingPathComponent("python/bin/python3.14"),
            appDir: devEnv("TESSERA_SHELL_APPDIR").map(fileURL) ?? resources.appendingPathComponent("app"),
            helpers: devEnv("TESSERA_SHELL_HELPERS").map(fileURL) ?? bundle.bundleURL.appendingPathComponent("Contents/Helpers"),
            licenses: resources.appendingPathComponent("licenses"),
            dataDir: devEnv("TESSERA_SHELL_HOME").map(fileURL)
                ?? fileURL(home).appendingPathComponent("Library/Application Support/Tessera"),
            logFile: logDir.appendingPathComponent("server.log"),
            version: bundle.infoDictionary?["CFBundleShortVersionString"] as? String ?? "dev")
    }

    /// Running straight off the disk image, or from the read-only copy Gatekeeper makes for
    /// quarantined apps that were never moved.
    var isTranslocatedOrOnDiskImage: Bool {
        isAppBundle && (bundlePath.contains("/AppTranslocation/") || bundlePath.hasPrefix("/Volumes/"))
    }

    var isInApplicationsFolder: Bool {
        let path = canonicalPath(bundlePath)
        return isInside(path, "/Applications") || isInside(path, canonicalPath(NSHomeDirectory() + "/Applications"))
    }
}

// MARK: - Preferences (UserDefaults, or a plist file during development)

final class Prefs {
    private let file: URL?
    private var values: [String: Any] = [:]

    init() {
        file = devEnv("TESSERA_SHELL_PREFS_FILE").map(fileURL)
        if let file, let d = NSDictionary(contentsOf: file) as? [String: Any] { values = d }
    }

    var usesUserDefaults: Bool { file == nil }

    func string(_ key: String) -> String? {
        file == nil ? UserDefaults.standard.string(forKey: key) : values[key] as? String
    }

    func bool(_ key: String) -> Bool {
        file == nil ? UserDefaults.standard.bool(forKey: key) : (values[key] as? Bool ?? false)
    }

    func set(_ value: Any, for key: String) {
        guard let file else { UserDefaults.standard.set(value, forKey: key); return }
        values[key] = value
        (values as NSDictionary).write(to: file, atomically: true)
    }

    static let closeBehaviors = ["ask", "quit", "keep"]

    var closeBehavior: String {
        get { string("closeBehavior").flatMap { Prefs.closeBehaviors.contains($0) ? $0 : nil } ?? "ask" }
        set { set(newValue, for: "closeBehavior") }
    }

    var welcomeDone: Bool {
        get { bool("welcomeDone") }
        set { set(newValue, for: "welcomeDone") }
    }
}

// MARK: - Ports

/// True when nothing answers on 127.0.0.1:port and we could bind it ourselves.
func portIsFree(_ port: Int) -> Bool {
    func withAddr<T>(_ body: (UnsafePointer<sockaddr>, socklen_t) -> T) -> T {
        var addr = sockaddr_in()
        addr.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
        addr.sin_family = sa_family_t(AF_INET)
        addr.sin_port = in_port_t(UInt16(port).bigEndian)
        addr.sin_addr.s_addr = inet_addr("127.0.0.1")
        return withUnsafePointer(to: &addr) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { body($0, socklen_t(MemoryLayout<sockaddr_in>.size)) }
        }
    }
    let probe = socket(AF_INET, SOCK_STREAM, 0)
    guard probe >= 0 else { return false }
    let answered = withAddr { connect(probe, $0, $1) } == 0
    close(probe)
    if answered { return false }

    let s = socket(AF_INET, SOCK_STREAM, 0)
    guard s >= 0 else { return false }
    defer { close(s) }
    var one: Int32 = 1  // the server (werkzeug) also binds with SO_REUSEADDR, so TIME_WAIT isn't "busy"
    setsockopt(s, SOL_SOCKET, SO_REUSEADDR, &one, socklen_t(MemoryLayout<Int32>.size))
    return withAddr { bind(s, $0, $1) } == 0
}

func choosePort() -> Int? {
    (preferredPort..<(preferredPort + 40)).first(where: portIsFree)
}

// MARK: - Server child process

final class ServerController {
    let layout: Layout
    private(set) var process: Process?
    private var stdinPipe: Pipe?
    private(set) var port = 0
    /// This launch's secret (TESSERA_TOKEN); a new one on every start.
    private(set) var token = ""
    private var stopping = false
    /// Called on the main thread when the server exits without being asked to, with a description.
    var onUnexpectedExit: ((String) -> Void)?

    init(layout: Layout) { self.layout = layout }

    var isRunning: Bool { process?.isRunning ?? false }

    /// True once the child itself (not some other process) is listening on its port.
    var childIsListening: Bool {
        guard let p = process, p.isRunning else { return false }
        return processListens(p.processIdentifier, on: port)
    }

    enum StartError: LocalizedError {
        case missingFiles(String), noPort, spawn(String)
        var errorDescription: String? {
            switch self {
            case .missingFiles(let p): return "Tessera's files are incomplete (\(p) is missing). Download Tessera again."
            case .noPort: return "No free local port was found between \(preferredPort) and \(preferredPort + 39)."
            case .spawn(let m): return "The Tessera server couldn't start: \(m)"
            }
        }
    }

    func start() throws {
        let fm = FileManager.default
        for url in [layout.python, layout.launchScript] where !fm.fileExists(atPath: url.path) {
            throw StartError.missingFiles(url.path)
        }
        guard let token = makeToken() else { throw StartError.spawn("macOS couldn't create a random key.") }
        guard let port = choosePort() else { throw StartError.noPort }
        self.port = port
        self.token = token

        // Private like the server makes it (0700): it holds the library, settings and the per-launch secret.
        try? fm.createDirectory(at: layout.dataDir, withIntermediateDirectories: true,
                                attributes: [.posixPermissions: 0o700])
        let log = try openLog()
        log.write("\n==== Tessera \(layout.version) starting on port \(port) at \(Date()) ====\n".data(using: .utf8)!)

        var e: [String: String] = [:]
        let inherited = ProcessInfo.processInfo.environment
        for key in ["HOME", "USER", "LOGNAME", "TMPDIR", "SHELL", "LANG", "LC_ALL", "LC_CTYPE", "__CF_USER_TEXT_ENCODING"] {
            if let v = inherited[key] { e[key] = v }
        }
        if e["LANG"] == nil { e["LANG"] = "en_US.UTF-8" }
        e["TESSERA_INSTALL"] = "app"
        e["TESSERA_HOME"] = layout.dataDir.path
        e["PORT"] = String(port)
        e["TESSERA_TOKEN"] = token
        e["NO_BROWSER"] = "1"
        e["PYTHONDONTWRITEBYTECODE"] = "1"
        e["PATH"] = "\(layout.helpers.path):/usr/bin:/bin:/usr/sbin:/sbin"

        let p = Process()
        p.executableURL = layout.python
        p.arguments = ["-I", "-B", layout.launchScript.path]
        p.currentDirectoryURL = layout.appDir
        p.environment = e
        let pipe = Pipe()  // the server stops itself when this reaches EOF (we quit or crashed)
        p.standardInput = pipe
        p.standardOutput = log
        p.standardError = log
        p.terminationHandler = { [weak self] proc in
            let status = proc.terminationStatus
            let how = proc.terminationReason == .uncaughtSignal ? "was stopped by signal \(status)" : "quit (exit status \(status))"
            DispatchQueue.main.async {
                guard let self, self.process === proc else { return }
                let expected = self.stopping
                self.process = nil
                self.stdinPipe = nil
                if !expected { self.onUnexpectedExit?(how) }
            }
        }
        stopping = false
        do { try p.run() } catch { throw StartError.spawn(error.localizedDescription) }
        try? log.close()  // the child has its own copy
        process = p
        stdinPipe = pipe
    }

    private func openLog() throws -> FileHandle {
        let fm = FileManager.default
        let url = layout.logFile
        try fm.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true,
                               attributes: [.posixPermissions: 0o700])
        if let size = (try? fm.attributesOfItem(atPath: url.path))?[.size] as? Int, size > 5_000_000 {
            let old = url.appendingPathExtension("1")
            try? fm.removeItem(at: old)
            try? fm.moveItem(at: url, to: old)
        }
        if !fm.fileExists(atPath: url.path) {
            fm.createFile(atPath: url.path, contents: nil, attributes: [.posixPermissions: 0o600])
        }
        let h = try FileHandle(forWritingTo: url)
        h.seekToEndOfFile()
        return h
    }

    private static func signalGroup(_ pid: pid_t, _ sig: Int32) {
        // launch.py makes itself a process-group leader so ffmpeg children go too; fall back to
        // the single process if it hasn't got that far yet.
        if kill(-pid, sig) != 0 { kill(pid, sig) }
    }

    /// Close stdin, SIGTERM, wait up to `grace`, then SIGKILL. Completion runs on the main thread.
    func stop(grace: TimeInterval = 2, completion: (() -> Void)? = nil) {
        guard let p = process, p.isRunning else { completion?(); return }
        stopping = true
        try? stdinPipe?.fileHandleForWriting.close()
        let pid = p.processIdentifier
        ServerController.signalGroup(pid, SIGTERM)
        DispatchQueue.global(qos: .userInitiated).async {
            let deadline = Date().addingTimeInterval(grace)
            while p.isRunning && Date() < deadline { usleep(50_000) }
            if p.isRunning { ServerController.signalGroup(pid, SIGKILL) }
            kill(-pid, SIGKILL)  // stragglers left in the group (ESRCH if none)
            DispatchQueue.main.async { completion?() }
        }
    }

    /// Blocking variant for signal handlers and applicationWillTerminate.
    func stopNow(grace: TimeInterval = 2) {
        guard let p = process, p.isRunning else { return }
        stopping = true
        try? stdinPipe?.fileHandleForWriting.close()
        let pid = p.processIdentifier
        ServerController.signalGroup(pid, SIGTERM)
        let deadline = Date().addingTimeInterval(grace)
        while p.isRunning && Date() < deadline { usleep(50_000) }
        if p.isRunning { ServerController.signalGroup(pid, SIGKILL) }
        kill(-pid, SIGKILL)
    }

    func logTail(lines: Int = 40) -> String {
        guard let h = try? FileHandle(forReadingFrom: layout.logFile) else { return "(no log yet)" }
        defer { try? h.close() }
        let size = h.seekToEndOfFile()
        h.seek(toFileOffset: size > 65536 ? size - 65536 : 0)
        var text = String(decoding: h.readDataToEndOfFile(), as: UTF8.self)
        if let run = text.range(of: "\n==== Tessera ", options: .backwards) {  // only this run's output
            text = String(text[text.index(after: run.lowerBound)...])
        }
        return text.split(separator: "\n", omittingEmptySubsequences: false).suffix(lines).joined(separator: "\n")
    }
}

// MARK: - Native views shown before the editor is ready

func label(_ text: String, size: CGFloat, weight: NSFont.Weight = .regular, color: NSColor = .labelColor) -> NSTextField {
    let l = NSTextField(wrappingLabelWithString: text)
    l.font = .systemFont(ofSize: size, weight: weight)
    l.textColor = color
    l.alignment = .center
    l.isSelectable = false
    return l
}

func centeredStack(_ views: [NSView], spacing: CGFloat) -> NSView {
    let root = NSView()
    let stack = NSStackView(views: views)
    stack.orientation = .vertical
    stack.alignment = .centerX
    stack.spacing = spacing
    stack.translatesAutoresizingMaskIntoConstraints = false
    root.addSubview(stack)
    NSLayoutConstraint.activate([
        stack.centerXAnchor.constraint(equalTo: root.centerXAnchor),
        stack.centerYAnchor.constraint(equalTo: root.centerYAnchor),
        stack.widthAnchor.constraint(lessThanOrEqualTo: root.widthAnchor, constant: -80),
        stack.widthAnchor.constraint(lessThanOrEqualToConstant: 720),
    ])
    return root
}

func makeLoadingView() -> NSView {
    let icon = NSImageView(image: NSApp.applicationIconImage)
    icon.translatesAutoresizingMaskIntoConstraints = false
    icon.widthAnchor.constraint(equalToConstant: 96).isActive = true
    icon.heightAnchor.constraint(equalToConstant: 96).isActive = true
    let spinner = NSProgressIndicator()
    spinner.style = .spinning
    spinner.controlSize = .small
    spinner.startAnimation(nil)
    return centeredStack([icon, label("Starting Tessera…", size: 15, weight: .medium), spinner], spacing: 14)
}

func makeStoppedView(message: String, log: String, target: AnyObject) -> NSView {
    let title = label("Tessera stopped", size: 22, weight: .semibold)
    let body = label(message, size: 13, color: .secondaryLabelColor)

    let scroll = NSScrollView()
    scroll.hasVerticalScroller = true
    scroll.borderType = .bezelBorder
    scroll.translatesAutoresizingMaskIntoConstraints = false
    scroll.widthAnchor.constraint(equalToConstant: 680).isActive = true
    scroll.heightAnchor.constraint(equalToConstant: 260).isActive = true
    let text = NSTextView(frame: NSRect(x: 0, y: 0, width: 680, height: 260))
    text.isEditable = false
    text.isSelectable = true
    text.font = .monospacedSystemFont(ofSize: 11, weight: .regular)
    text.string = log
    text.textContainerInset = NSSize(width: 6, height: 6)
    text.autoresizingMask = [.width]
    scroll.documentView = text
    text.scrollToEndOfDocument(nil)

    let restart = NSButton(title: "Restart", target: target, action: #selector(AppDelegate.restartServer(_:)))
    restart.keyEquivalent = "\r"
    let showLog = NSButton(title: "Show Log in Finder", target: target, action: #selector(AppDelegate.showLog(_:)))
    let quit = NSButton(title: "Quit", target: NSApp, action: #selector(NSApplication.terminate(_:)))
    let buttons = NSStackView(views: [quit, showLog, restart])
    buttons.spacing = 10

    return centeredStack([title, body, scroll, buttons], spacing: 14)
}

// MARK: - App delegate

@MainActor
final class AppDelegate: NSObject, NSApplicationDelegate, NSWindowDelegate, WKNavigationDelegate, WKUIDelegate,
    WKScriptMessageHandlerWithReply, WKDownloadDelegate, NSMenuItemValidation
{
    let layout = Layout.resolve()
    let prefs = Prefs()
    lazy var server = ServerController(layout: layout)
    let http: URLSession = {
        let c = URLSessionConfiguration.ephemeral
        c.timeoutIntervalForRequest = 2
        c.connectionProxyDictionary = [:]  // never send 127.0.0.1 traffic through a proxy
        return URLSession(configuration: c)
    }()

    var window: NSWindow!
    var container: NSView!
    var webView: WKWebView!
    var editorShowing = false
    var startGeneration = 0
    var quitConfirmed = false
    var signalSources: [DispatchSourceSignal] = []
    var downloadDestinations: [ObjectIdentifier: URL] = [:]

    var origin: String { "http://127.0.0.1:\(server.port)" }

    // MARK: Launch

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.mainMenu = buildMainMenu()
        buildWindow()
        installSignalHandlers()
        server.onUnexpectedExit = { [weak self] how in
            self?.showStopped("The Tessera server \(how) unexpectedly. The last lines of its log are below.")
        }
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        startServer()
        if layout.isTranslocatedOrOnDiskImage { DispatchQueue.main.async { self.recommendApplicationsFolder() } }
    }

    func applicationSupportsSecureRestorableState(_ app: NSApplication) -> Bool { true }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { false }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        if !window.isVisible { window.makeKeyAndOrderFront(nil) }
        return true
    }

    func buildWindow() {
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1320, height: 860),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        window.title = "Tessera"
        window.minSize = NSSize(width: 900, height: 600)
        window.isRestorable = false
        window.isReleasedWhenClosed = false
        window.delegate = self
        window.collectionBehavior.insert(.fullScreenPrimary)
        window.center()
        if prefs.usesUserDefaults { window.setFrameAutosaveName("TesseraMainWindow") }
        container = NSView()
        window.contentView = container

        let config = WKWebViewConfiguration()
        config.websiteDataStore = devEnv("TESSERA_SHELL_EPHEMERAL") == "1" ? .nonPersistent() : .default()
        config.userContentController.addScriptMessageHandler(self, contentWorld: .page, name: "tessera")
        config.preferences.javaScriptCanOpenWindowsAutomatically = false
        config.preferences.isElementFullscreenEnabled = true
        config.mediaTypesRequiringUserActionForPlayback = []
        webView = WKWebView(frame: .zero, configuration: config)
        webView.navigationDelegate = self
        webView.uiDelegate = self
        webView.allowsBackForwardNavigationGestures = false
        webView.allowsMagnification = false
        if #available(macOS 13.3, *) { webView.isInspectable = devEnv("TESSERA_SHELL_INSPECTABLE") == "1" }
        show(makeLoadingView())
    }

    func show(_ view: NSView) {
        container.subviews.forEach { $0.removeFromSuperview() }
        view.frame = container.bounds
        view.autoresizingMask = [.width, .height]
        container.addSubview(view)
        editorShowing = view === webView
        if editorShowing { window.makeFirstResponder(webView) }
    }

    func installSignalHandlers() {
        // `kill`/logout from outside: stop the server cleanly instead of leaving it to the stdin watchdog.
        for sig in [SIGTERM, SIGINT, SIGHUP] {
            signal(sig, SIG_IGN)
            let src = DispatchSource.makeSignalSource(signal: sig, queue: .main)
            src.setEventHandler { [weak self] in
                self?.server.stopNow()
                exit(0)
            }
            src.resume()
            signalSources.append(src)
        }
        signal(SIGPIPE, SIG_IGN)
    }

    func recommendApplicationsFolder() {
        let alert = NSAlert()
        alert.messageText = "Move Tessera to your Applications folder"
        alert.informativeText = "Tessera is running from the disk image or a temporary location. It works, but to keep it: "
            + "quit Tessera, drag it into Applications, and open it from there. Opening at login only works from Applications."
        alert.addButton(withTitle: "OK")
        alert.beginSheetModal(for: window)
    }

    // MARK: Server lifecycle

    func startServer() {
        startGeneration += 1
        let generation = startGeneration
        show(makeLoadingView())
        do {
            try server.start()
        } catch {
            showStopped(error.localizedDescription)
            return
        }
        let ucc = webView.configuration.userContentController
        ucc.removeAllUserScripts()
        ucc.addUserScript(WKUserScript(source: bridgeScript(), injectionTime: .atDocumentStart,
                                       forMainFrameOnly: true, in: .page))
        poll(generation: generation, deadline: Date().addingTimeInterval(startupTimeout))
    }

    /// A request to our own server, carrying this launch's token.
    func apiRequest(_ path: String) -> URLRequest {
        var r = URLRequest(url: URL(string: "\(origin)\(path)")!)
        r.setValue(server.token, forHTTPHeaderField: tokenHeader)
        return r
    }

    /// The first page: the server trades the token for a session cookie and redirects to "/".
    var bootstrapURL: URL { URL(string: "\(origin)/?token=\(server.token)")! }

    enum Readiness { case waiting, ready, refused(String) }

    func poll(generation: Int, deadline: Date) {
        guard generation == startGeneration, server.isRunning else { return }  // exit handler shows the error
        if Date() > deadline {
            server.stop()
            showStopped("Tessera didn't start within \(Int(startupTimeout)) seconds. The last lines of its log are below.")
            return
        }
        let again = { DispatchQueue.main.asyncAfter(deadline: .now() + 0.25) { self.poll(generation: generation, deadline: deadline) } }
        // Never send the token until our own child holds the port: whoever else answers there could keep it.
        guard server.childIsListening else { again(); return }
        let expectedProof = proofFor(server.token)
        let port = server.port
        http.dataTask(with: apiRequest("/api/capabilities")) { data, response, _ in
            var state = Readiness.waiting
            let status = (response as? HTTPURLResponse)?.statusCode
            let caps = data.flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }
            if status == 200, let caps {
                let isAppServer = caps["app"] as? String == "Tessera" && caps["install"] as? String == "app"
                if isAppServer && caps["proof"] as? String == expectedProof {
                    state = .ready
                } else {
                    state = .refused("Something other than Tessera's own server answered on port \(port), "
                        + "so Tessera didn't open it. Restart Tessera to try again.")
                }
            } else if status == 403 {
                state = .refused("Tessera's server didn't accept the app's key. Restart Tessera to try again; "
                    + "if this keeps happening, download Tessera again.")
            }
            DispatchQueue.main.async {
                guard generation == self.startGeneration else { return }
                switch state {
                case .ready:
                    self.webView.load(URLRequest(url: self.bootstrapURL))
                case .refused(let why):
                    self.showStopped(why)
                    self.server.stop()
                case .waiting:
                    again()
                }
            }
        }.resume()
    }

    func showStopped(_ message: String) {
        startGeneration += 1  // cancel any polling still in flight
        show(makeStoppedView(message: message, log: server.logTail(), target: self))
    }

    @objc func restartServer(_ sender: Any?) {
        server.stop { [weak self] in self?.startServer() }
    }

    @objc func showLog(_ sender: Any?) {
        NSWorkspace.shared.activateFileViewerSelecting([layout.logFile])
    }

    // MARK: Quit and close

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        guard !quitConfirmed, editorShowing else { return shutDownThenTerminate() }
        var answered = false
        let decide: (Bool) -> Void = { [weak self] busy in
            guard let self, !answered else { return }
            answered = true
            if !busy { _ = self.shutDownThenTerminate(); return }
            let alert = NSAlert()
            alert.messageText = "An export is still running"
            alert.informativeText = "If you quit now, the export stops and its file won't be saved."
            alert.addButton(withTitle: "Keep Working")
            alert.addButton(withTitle: "Quit Anyway")
            if !self.window.isVisible { self.window.makeKeyAndOrderFront(nil) }
            alert.beginSheetModal(for: self.window) { response in
                if response == .alertSecondButtonReturn {
                    _ = self.shutDownThenTerminate()
                } else {
                    NSApp.reply(toApplicationShouldTerminate: false)
                }
            }
        }
        webView.evaluateJavaScript("!!(window.tesseraEditor && window.tesseraEditor.isBusy && window.tesseraEditor.isBusy())") {
            result, _ in decide(result as? Bool ?? false)
        }
        // A hung page must never stop the app from quitting.
        DispatchQueue.main.asyncAfter(deadline: .now() + 2) { decide(false) }
        return .terminateLater
    }

    private func shutDownThenTerminate() -> NSApplication.TerminateReply {
        quitConfirmed = true
        startGeneration += 1
        guard server.isRunning else {
            NSApp.reply(toApplicationShouldTerminate: true)
            return .terminateLater
        }
        server.stop { NSApp.reply(toApplicationShouldTerminate: true) }
        return .terminateLater
    }

    func applicationWillTerminate(_ notification: Notification) {
        server.stopNow()
    }

    func windowShouldClose(_ sender: NSWindow) -> Bool {
        switch prefs.closeBehavior {
        case "quit":
            NSApp.terminate(nil)
        case "keep":
            window.orderOut(nil)  // keep the page alive so the collage is exactly as left
        default:
            let alert = NSAlert()
            alert.messageText = "Quit Tessera when you close the window, or keep it running in the Dock?"
            alert.informativeText = "Tessera remembers your choice. You can change it any time in Settings."
            alert.addButton(withTitle: "Quit")
            alert.addButton(withTitle: "Keep Running")
            alert.beginSheetModal(for: window) { [weak self] response in
                guard let self else { return }
                let keep = response == .alertSecondButtonReturn
                self.prefs.closeBehavior = keep ? "keep" : "quit"
                if keep { self.window.orderOut(nil) } else { NSApp.terminate(nil) }
            }
        }
        return false
    }

    // MARK: Menus

    func buildMainMenu() -> NSMenu {
        let main = NSMenu()
        func submenu(_ title: String) -> NSMenu {
            let item = NSMenuItem(title: title, action: nil, keyEquivalent: "")
            let menu = NSMenu(title: title)
            item.submenu = menu
            main.addItem(item)
            return menu
        }
        func add(_ menu: NSMenu, _ title: String, _ action: Selector?, _ key: String = "",
                 _ mods: NSEvent.ModifierFlags = .command, target: AnyObject? = nil) {
            let item = NSMenuItem(title: title, action: action, keyEquivalent: key)
            item.keyEquivalentModifierMask = mods
            item.target = target
            menu.addItem(item)
        }

        let app = submenu("Tessera")
        add(app, "About Tessera", #selector(showAbout(_:)), target: self)
        app.addItem(.separator())
        add(app, "Settings…", #selector(openSettings(_:)), ",", target: self)
        app.addItem(.separator())
        let services = NSMenu(title: "Services")
        let servicesItem = NSMenuItem(title: "Services", action: nil, keyEquivalent: "")
        servicesItem.submenu = services
        app.addItem(servicesItem)
        NSApp.servicesMenu = services
        app.addItem(.separator())
        add(app, "Hide Tessera", #selector(NSApplication.hide(_:)), "h")
        add(app, "Hide Others", #selector(NSApplication.hideOtherApplications(_:)), "h", [.command, .option])
        add(app, "Show All", #selector(NSApplication.unhideAllApplications(_:)))
        app.addItem(.separator())
        add(app, "Quit Tessera", #selector(NSApplication.terminate(_:)), "q")

        let edit = submenu("Edit")
        add(edit, "Undo", #selector(editorUndo(_:)), "z", target: self)
        add(edit, "Redo", #selector(editorRedo(_:)), "z", [.command, .shift], target: self)
        edit.addItem(.separator())
        add(edit, "Cut", #selector(NSText.cut(_:)), "x")
        add(edit, "Copy", #selector(NSText.copy(_:)), "c")
        add(edit, "Paste", #selector(NSText.paste(_:)), "v")
        add(edit, "Select All", #selector(NSText.selectAll(_:)), "a")

        let view = submenu("View")
        add(view, "Enter Full Screen", #selector(NSWindow.toggleFullScreen(_:)), "f", [.command, .control])

        let win = submenu("Window")
        add(win, "Minimize", #selector(NSWindow.performMiniaturize(_:)), "m")
        add(win, "Zoom", #selector(NSWindow.performZoom(_:)))
        add(win, "Close", #selector(NSWindow.performClose(_:)), "w")
        win.addItem(.separator())
        add(win, "Bring All to Front", #selector(NSApplication.arrangeInFront(_:)))
        NSApp.windowsMenu = win

        let help = submenu("Help")
        add(help, "Tessera on GitHub", #selector(openGitHub(_:)), target: self)
        add(help, "Third-party Licenses", #selector(openLicenses(_:)), target: self)
        add(help, "Show Server Log", #selector(showLog(_:)), target: self)
        NSApp.helpMenu = help
        return main
    }

    func validateMenuItem(_ item: NSMenuItem) -> Bool {
        switch item.action {
        case #selector(openSettings(_:)), #selector(editorUndo(_:)), #selector(editorRedo(_:)):
            // Undo/Redo stay available in sheets (text fields) even when the editor isn't up.
            return editorShowing || (item.action != #selector(openSettings(_:)) && NSApp.keyWindow !== window)
        default:
            return true
        }
    }

    @objc func showAbout(_ sender: Any?) {
        let body: [NSAttributedString.Key: Any] = [.font: NSFont.systemFont(ofSize: 11), .foregroundColor: NSColor.labelColor]
        let credits = NSMutableAttributedString()
        func text(_ s: String) { credits.append(NSAttributedString(string: s, attributes: body)) }
        func link(_ s: String, _ url: String) {
            var attrs = body
            attrs[.link] = URL(string: url)!
            credits.append(NSAttributedString(string: s, attributes: attrs))
        }
        text("Made by ")
        link("Aditya Seth", "https://adityaseth.in")
        text("\n")
        link("Tessera on GitHub", gitHubURL.absoluteString)
        text("  ·  ")
        link("@AdityaSeth777", "https://github.com/AdityaSeth777")
        text("\n\nVideo is encoded with FFmpeg (ffmpeg.org), included under the GNU General Public License "
            + "version 2 or later and built with x264, x265 and dav1d. "
            + "See Help → Third-party Licenses for every license and where to get the source.")
        let center = NSMutableParagraphStyle()
        center.alignment = .center
        credits.addAttribute(.paragraphStyle, value: center, range: NSRange(location: 0, length: credits.length))
        NSApp.orderFrontStandardAboutPanel(options: [
            .applicationName: "Tessera",
            .applicationVersion: layout.version,
            .version: "",
            .credits: credits,
        ])
        NSApp.activate(ignoringOtherApps: true)
    }

    @objc func openSettings(_ sender: Any?) {
        window.makeKeyAndOrderFront(nil)
        webView.evaluateJavaScript("""
            (function(){var e=window.tesseraEditor;if(e&&typeof e.openSettings==='function'){e.openSettings();return true}
            var b=document.getElementById('btnSettings');if(b){b.click();return true}return false})()
            """)
    }

    /// Text fields keep their native undo; everything else is the editor's collage undo.
    private func editorHistory(_ action: String, nativeSelector: Selector) {
        guard NSApp.keyWindow === window, editorShowing else {
            NSApp.sendAction(nativeSelector, to: nil, from: self)
            return
        }
        let js = """
            (function(){var a=document.activeElement;
            if(a&&a.closest&&a.closest('textarea,[contenteditable]:not([contenteditable=false]),input:not([type=range]):not([type=checkbox]):not([type=radio]):not([type=color]):not([type=button]):not([type=submit]):not([type=file])'))return 'text';
            var e=window.tesseraEditor;if(e&&typeof e.\(action)==='function'){e.\(action)();return 'done'}return 'none'})()
            """
        webView.evaluateJavaScript(js) { result, _ in
            if result as? String == "text" { NSApp.sendAction(nativeSelector, to: nil, from: self) }
        }
    }

    @objc func editorUndo(_ sender: Any?) { editorHistory("undo", nativeSelector: Selector(("undo:"))) }
    @objc func editorRedo(_ sender: Any?) { editorHistory("redo", nativeSelector: Selector(("redo:"))) }

    @objc func openGitHub(_ sender: Any?) { NSWorkspace.shared.open(gitHubURL) }

    @objc func openLicenses(_ sender: Any?) {
        if FileManager.default.fileExists(atPath: layout.licenses.path) {
            NSWorkspace.shared.open(layout.licenses)
        } else {
            NSWorkspace.shared.open(gitHubURL)
        }
    }

    // MARK: Native bridge

    func bridgeScript() -> String {
        let originJSON = jsonString(origin)
        let versionJSON = jsonString(layout.version)
        return """
            (function () {
              if (location.origin !== \(originJSON)) return;
              var h = window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.tessera;
              if (!h) return;
              var call = function (cmd, args) { return h.postMessage({ cmd: cmd, args: args || {} }); };
              var api = {
                version: \(versionJSON),
                pickFolder: function (initialPath) { return call('pickFolder', { path: initialPath == null ? null : String(initialPath) }); },
                revealFile: function (absPath) { return call('revealFile', { path: String(absPath) }); },
                openFile: function (absPath) { return call('openFile', { path: String(absPath) }); },
                getLoginItem: function () { return call('getLoginItem'); },
                setLoginItem: function (enabled) { return call('setLoginItem', { enabled: !!enabled }); },
                getCloseBehavior: function () { return call('getCloseBehavior'); },
                setCloseBehavior: function (value) { return call('setCloseBehavior', { value: String(value) }); },
                welcomeNeeded: function () { return call('welcomeNeeded'); },
                markWelcomeDone: function () { return call('markWelcomeDone').then(function () {}); },
                copyText: function (text) { return call('copyText', { text: String(text) }); }
              };
              Object.defineProperty(window, 'tesseraNative', { value: Object.freeze(api), writable: false, configurable: false });
            })();
            """
    }

    func jsonString(_ s: String) -> String {
        let data = try! JSONSerialization.data(withJSONObject: [s])
        return String(String(decoding: data, as: UTF8.self).dropFirst().dropLast())
    }

    func isOwnFrame(_ frame: WKFrameInfo) -> Bool {
        let o = frame.securityOrigin
        return o.protocol == "http" && o.host == "127.0.0.1" && o.port == server.port && server.port != 0
    }

    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage,
                               replyHandler: @escaping @MainActor @Sendable (Any?, String?) -> Void) {
        guard message.webView === webView, message.frameInfo.isMainFrame, isOwnFrame(message.frameInfo) else {
            replyHandler(nil, "Not allowed")
            return
        }
        guard let body = message.body as? [String: Any], let cmd = body["cmd"] as? String else {
            replyHandler(nil, "Bad request")
            return
        }
        let args = body["args"] as? [String: Any] ?? [:]
        switch cmd {
        case "pickFolder":
            pickFolder(initial: args["path"] as? String) { replyHandler($0 ?? NSNull(), nil) }
        case "revealFile", "openFile":
            guard let path = args["path"] as? String, let allowed = allowedPath(path) else { replyHandler(false, nil); return }
            replyHandler(cmd == "revealFile" ? reveal(allowed) : open(allowed), nil)
        case "getLoginItem":
            replyHandler(loginItemState(), nil)
        case "setLoginItem":
            replyHandler(setLoginItem(args["enabled"] as? Bool ?? false), nil)
        case "getCloseBehavior":
            replyHandler(prefs.closeBehavior, nil)
        case "setCloseBehavior":
            guard let v = args["value"] as? String, Prefs.closeBehaviors.contains(v) else {
                replyHandler(nil, "Unknown close behavior")
                return
            }
            prefs.closeBehavior = v
            replyHandler(prefs.closeBehavior, nil)
        case "welcomeNeeded":
            replyHandler(!prefs.welcomeDone, nil)
        case "markWelcomeDone":
            prefs.welcomeDone = true
            replyHandler(NSNull(), nil)
        case "copyText":
            // navigator.clipboard isn't dependable in WKWebView; the editor's Copy buttons go through here.
            guard let text = args["text"] as? String, !text.isEmpty, text.count <= 10_000 else {
                replyHandler(false, nil)
                return
            }
            NSPasteboard.general.clearContents()
            replyHandler(NSPasteboard.general.setString(text, forType: .string), nil)
        default:
            replyHandler(nil, "Unknown command")
        }
    }

    func pickFolder(initial: String?, completion: @escaping (String?) -> Void) {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.canCreateDirectories = true
        panel.allowsMultipleSelection = false
        panel.prompt = "Choose"
        panel.message = "Choose where Tessera saves exported collages."
        var start = fileURL(initial ?? (NSHomeDirectory() + "/Pictures"))
        while !FileManager.default.fileExists(atPath: start.path) && start.path != "/" {
            start = start.deletingLastPathComponent()
        }
        panel.directoryURL = start
        if !window.isVisible { window.makeKeyAndOrderFront(nil) }
        panel.beginSheetModal(for: window) { response in
            completion(response == .OK ? panel.url?.path : nil)
        }
    }

    /// The export folder, read from <dataDir>/settings.json on disk each time (never over HTTP, which
    /// the page could influence), canonicalized. nil when it's missing, relative or too broad.
    func exportDir() -> String? {
        var dir: Any? = homeDirectory() + "/Pictures/Tessera"  // settings.defaults() for the app
        let file = layout.dataDir.appendingPathComponent("settings.json")
        if let data = try? Data(contentsOf: file),
           let s = try? JSONSerialization.jsonObject(with: data) as? [String: Any], s.keys.contains("exportDir") {
            dir = s["exportDir"]
        }
        guard let path = dir as? String, path.hasPrefix("/") else { return nil }
        let canonical = canonicalPath(path)
        return isBroadRoot(canonical) ? nil : canonical
    }

    /// The export folder and the Tessera data folder.
    func allowedRoots() -> [String] {
        [canonicalPath(layout.dataDir.path)] + (exportDir().map { [$0] } ?? [])
    }

    /// The canonical path if it exists inside an allowed root, else nil.
    func allowedPath(_ path: String) -> URL? {
        guard path.hasPrefix("/") else { return nil }
        let resolved = canonicalPath(path)
        let ok = FileManager.default.fileExists(atPath: resolved) && allowedRoots().contains { isInside(resolved, $0) }
        return ok ? URL(fileURLWithPath: resolved) : nil
    }

    func reveal(_ url: URL) -> Bool {
        var isDir: ObjCBool = false
        FileManager.default.fileExists(atPath: url.path, isDirectory: &isDir)
        if isDir.boolValue && !NSWorkspace.shared.isFilePackage(atPath: url.path) {
            return NSWorkspace.shared.selectFile(nil, inFileViewerRootedAtPath: url.path)
        }
        NSWorkspace.shared.activateFileViewerSelecting([url])
        return true
    }

    /// Opens images, videos and plain folders only: never apps, scripts or other launchable files.
    func open(_ url: URL) -> Bool {
        let ws = NSWorkspace.shared
        var isDir: ObjCBool = false
        FileManager.default.fileExists(atPath: url.path, isDirectory: &isDir)
        if isDir.boolValue {
            return ws.isFilePackage(atPath: url.path) ? false : ws.open(url)
        }
        let type = (try? url.resourceValues(forKeys: [.contentTypeKey]))?.contentType
            ?? UTType(filenameExtension: url.pathExtension)
        guard let type, type.conforms(to: .image) || type.conforms(to: .audiovisualContent),
              !type.conforms(to: .svg)  // SVG usually opens in a browser, where its scripts run
        else { return false }
        return ws.open(url)
    }

    func loginItemState(reason override: String? = nil) -> [String: Any] {
        guard layout.isAppBundle else {
            return ["enabled": false, "status": "unavailable", "canChange": false,
                    "reason": "Opening at login is only available in the installed Tessera app."]
        }
        let status: String
        switch SMAppService.mainApp.status {
        case .enabled: status = "enabled"
        case .notRegistered: status = "notRegistered"
        case .requiresApproval: status = "requiresApproval"
        case .notFound: status = "notFound"
        @unknown default: status = "unavailable"
        }
        let canChange = layout.isInApplicationsFolder
        var reason: Any = NSNull()
        if let override {
            reason = override
        } else if !canChange {
            reason = "Move Tessera to your Applications folder to open it at login."
        } else if status == "requiresApproval" {
            reason = "Allow Tessera in System Settings → General → Login Items."
        }
        return ["enabled": status == "enabled", "status": status, "canChange": canChange, "reason": reason]
    }

    func setLoginItem(_ enabled: Bool) -> [String: Any] {
        let current = loginItemState()
        guard current["canChange"] as? Bool == true else { return current }
        let service = SMAppService.mainApp
        var failure: String?
        do {
            if enabled {
                if service.status != .enabled { try service.register() }
            } else if service.status == .enabled || service.status == .requiresApproval {
                try service.unregister()
            }
        } catch {
            failure = "macOS didn't allow that: \(error.localizedDescription)"
        }
        if enabled && service.status == .requiresApproval {
            SMAppService.openSystemSettingsLoginItems()
        }
        return loginItemState(reason: failure)
    }

    // MARK: Navigation policy

    func isOwnURL(_ url: URL) -> Bool {
        url.scheme == "http" && url.host == "127.0.0.1" && url.port == server.port
    }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping @MainActor @Sendable (WKNavigationActionPolicy) -> Void) {
        guard let url = action.request.url else { decisionHandler(.cancel); return }
        if isOwnURL(url) {
            if action.shouldPerformDownload { decisionHandler(.download); return }
            if url.path.hasPrefix("/exports/") {
                openExport(url)
                decisionHandler(.cancel)
                return
            }
            if action.targetFrame == nil {  // same-origin page asked for a new window: use the browser
                NSWorkspace.shared.open(url)
                decisionHandler(.cancel)
                return
            }
            decisionHandler(.allow)
            return
        }
        if url.scheme == "blob", action.shouldPerformDownload, url.absoluteString.hasPrefix("blob:\(origin)/") {
            decisionHandler(.download)
            return
        }
        if url.scheme == "http" || url.scheme == "https" {
            if action.navigationType == .linkActivated || action.targetFrame == nil { NSWorkspace.shared.open(url) }
        }
        decisionHandler(.cancel)
    }

    func webView(_ webView: WKWebView, decidePolicyFor response: WKNavigationResponse,
                 decisionHandler: @escaping @MainActor @Sendable (WKNavigationResponsePolicy) -> Void) {
        decisionHandler(response.canShowMIMEType ? .allow : .download)
    }

    /// window.open() lands here; never create a second web view.
    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                 for action: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let url = action.request.url {
            if isOwnURL(url) && url.path.hasPrefix("/exports/") {
                openExport(url)
            } else if url.scheme == "http" || url.scheme == "https" {
                NSWorkspace.shared.open(url)
            }
        }
        return nil
    }

    /// /exports/<name> -> the real file in the export folder, opened in its default app.
    func openExport(_ url: URL) {
        let name = (String(url.path.dropFirst("/exports/".count)) as NSString).lastPathComponent
        guard !name.isEmpty, name != ".", name != "..", let dir = exportDir(),
              let allowed = allowedPath((dir as NSString).appendingPathComponent(name)), open(allowed)
        else { NSSound.beep(); return }
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        if !editorShowing, let url = webView.url, isOwnURL(url) {
            show(webView)
            runSelfTestIfRequested()
        }
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        loadFailed(error)
    }

    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
        loadFailed(error)
    }

    private func loadFailed(_ error: Error) {
        let ns = error as NSError
        // Cancelled navigations (our own policy decisions, downloads) aren't failures.
        if ns.domain == NSURLErrorDomain && ns.code == NSURLErrorCancelled { return }
        if ns.domain == "WebKitErrorDomain" && (ns.code == 102 || ns.code == 204) { return }
        if !editorShowing { showStopped("The editor couldn't load: \(error.localizedDescription)") }
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        // Load through the token again (not reload()) in case the session cookie went with it;
        // the editor restores its collage from localStorage.
        if server.isRunning { webView.load(URLRequest(url: bootstrapURL)) }
    }

    // MARK: Downloads (fallback; the app normally uses Show in Finder)

    func webView(_ webView: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) {
        download.delegate = self
    }

    func webView(_ webView: WKWebView, navigationResponse: WKNavigationResponse, didBecome download: WKDownload) {
        download.delegate = self
    }

    func download(_ download: WKDownload, decideDestinationUsing response: URLResponse, suggestedFilename: String,
                  completionHandler: @escaping @MainActor @Sendable (URL?) -> Void) {
        let fm = FileManager.default
        let downloads = fm.urls(for: .downloadsDirectory, in: .userDomainMask).first
            ?? fileURL(NSHomeDirectory() + "/Downloads")
        var name = (suggestedFilename as NSString).lastPathComponent
        if name.isEmpty || name.hasPrefix(".") { name = "Tessera download" }
        let base = (name as NSString).deletingPathExtension
        let ext = (name as NSString).pathExtension
        var dest = downloads.appendingPathComponent(name)
        var n = 2
        while fm.fileExists(atPath: dest.path) {
            dest = downloads.appendingPathComponent(ext.isEmpty ? "\(base) \(n)" : "\(base) \(n).\(ext)")
            n += 1
        }
        downloadDestinations[ObjectIdentifier(download)] = dest
        completionHandler(dest)
    }

    func downloadDidFinish(_ download: WKDownload) {
        if let dest = downloadDestinations.removeValue(forKey: ObjectIdentifier(download)) {
            NSWorkspace.shared.activateFileViewerSelecting([dest])
        }
    }

    func download(_ download: WKDownload, didFailWithError error: Error, resumeData: Data?) {
        downloadDestinations.removeValue(forKey: ObjectIdentifier(download))
        let alert = NSAlert()
        alert.messageText = "The download failed"
        alert.informativeText = error.localizedDescription
        alert.beginSheetModal(for: window)
    }

    // MARK: Page UI: file inputs and JavaScript dialogs

    func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters, initiatedByFrame frame: WKFrameInfo,
                 completionHandler: @escaping @MainActor @Sendable ([URL]?) -> Void) {
        guard isOwnFrame(frame) else { completionHandler(nil); return }
        let panel = NSOpenPanel()
        panel.canChooseFiles = true
        panel.canChooseDirectories = parameters.allowsDirectories
        panel.allowsMultipleSelection = parameters.allowsMultipleSelection
        // Same as the page's accept="image/*,video/*,.heic,.heif,.hif,.mov,.mp4,.m4v" (WebKit doesn't pass it on).
        panel.allowedContentTypes = [.image, .audiovisualContent] + ["heic", "heif", "hif", "mov", "mp4", "m4v"]
            .compactMap { UTType(filenameExtension: $0) }
        panel.prompt = "Add"
        panel.beginSheetModal(for: window) { response in
            completionHandler(response == .OK ? panel.urls : nil)
        }
    }

    private func pageAlert(_ message: String, buttons: [String], frame: WKFrameInfo,
                           accessory: NSView? = nil, completion: @escaping (NSApplication.ModalResponse?) -> Void) {
        guard isOwnFrame(frame), window.isVisible else { completion(nil); return }
        let alert = NSAlert()
        alert.messageText = message
        buttons.forEach { alert.addButton(withTitle: $0) }
        alert.accessoryView = accessory
        alert.beginSheetModal(for: window) { completion($0) }
    }

    func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo,
                 completionHandler: @escaping @MainActor @Sendable () -> Void) {
        pageAlert(message, buttons: ["OK"], frame: frame) { _ in completionHandler() }
    }

    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo,
                 completionHandler: @escaping @MainActor @Sendable (Bool) -> Void) {
        pageAlert(message, buttons: ["OK", "Cancel"], frame: frame) { completionHandler($0 == .alertFirstButtonReturn) }
    }

    func webView(_ webView: WKWebView, runJavaScriptTextInputPanelWithPrompt prompt: String, defaultText: String?,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping @MainActor @Sendable (String?) -> Void) {
        let field = NSTextField(string: defaultText ?? "")
        field.frame = NSRect(x: 0, y: 0, width: 300, height: 24)
        pageAlert(prompt, buttons: ["OK", "Cancel"], frame: frame, accessory: field) {
            completionHandler($0 == .alertFirstButtonReturn ? field.stringValue : nil)
        }
    }

    // MARK: Development self-test

    func runSelfTestIfRequested() {
        #if TESSERA_DEV
        guard let dir = devEnv("TESSERA_SHELL_SELFTEST").map(fileURL) else { return }
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        NSLog("Tessera self-test: window number %d, port %d", window.windowNumber, server.port)
        let js = """
            const r = { title: document.title, origin: location.origin, hasNative: typeof window.tesseraNative,
                        hasEditor: typeof window.tesseraEditor };
            const n = window.tesseraNative;
            if (n) {
              r.version = n.version;
              r.frozen = Object.isFrozen(n);
              r.closeBefore = await n.getCloseBehavior();
              r.closeSet = await n.setCloseBehavior('keep');
              r.closeBad = await n.setCloseBehavior('bogus').then(() => 'accepted', (e) => 'rejected: ' + e.message);
              await n.setCloseBehavior(r.closeBefore);
              r.welcomeNeeded = await n.welcomeNeeded();
              r.login = await n.getLoginItem();
              r.revealOutside = await n.revealFile('/etc/hosts');
              r.openOutside = await n.openFile('/System/Applications/Calculator.app');
              r.openTraversal = await n.openFile(\(jsonString(layout.dataDir.path)) + '/../../../../../etc/hosts');
            }
            r.shellExportDir = \(jsonString(exportDir() ?? "(none)"));
            r.shellRoots = \(jsonString(allowedRoots().joined(separator: "|")));
            r.probes = {};
            for (const p of \(jsonString(devEnv("TESSERA_SHELL_SELFTEST_PROBES") ?? "")).split('|').filter(Boolean)) {
              r.probes[p] = n ? await n.openFile(p) : null;
            }
            r.href = location.href;
            r.caps = await (await fetch('/api/capabilities')).json();
            const bare = await fetch('/api/capabilities', { credentials: 'omit' });
            r.withoutCookie = { status: bare.status, body: await bare.text() };
            if (window.tesseraEditor && window.tesseraEditor.isBusy) r.busy = window.tesseraEditor.isBusy();
            return JSON.stringify(r);
            """
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.5) {
            self.webView.callAsyncJavaScript(js, arguments: [:], in: nil, in: .page) { result in
                let text: String
                switch result {
                case .success(let v): text = v as? String ?? "\(v)"
                case .failure(let e): text = "{\"error\": \(self.jsonString(e.localizedDescription))}"
                }
                try? text.write(to: dir.appendingPathComponent("selftest.json"), atomically: true, encoding: .utf8)
                self.webView.takeSnapshot(with: nil) { image, _ in
                    if let image, let tiff = image.tiffRepresentation, let rep = NSBitmapImageRep(data: tiff),
                       let png = rep.representation(using: .png, properties: [:]) {
                        try? png.write(to: dir.appendingPathComponent("snapshot.png"))
                    }
                    if devEnv("TESSERA_SHELL_SELFTEST_QUIT") == "1" { NSApp.terminate(nil) }
                }
            }
        }
        #endif
    }
}

// MARK: - Main

MainActor.assumeIsolated {
    let app = NSApplication.shared
    let delegate = AppDelegate()
    app.delegate = delegate
    app.setActivationPolicy(.regular)
    app.run()
}
