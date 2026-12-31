import UniformTypeIdentifiers
import WebKit

/// Serves the web app inside the app under one origin (arvolt-app://app):
/// pages, scripts and photos come from the bundle, /api/* goes to the backend.
/// So the frontend runs unchanged, with its relative URLs.
final class AppSchemeHandler: NSObject, WKURLSchemeHandler {
    static let scheme = "arvolt-app"
    static let startURL = URL(string: "\(scheme)://app/")!

    private let root = Bundle.main.resourceURL!.appendingPathComponent("frontend", isDirectory: true).standardizedFileURL
    private var running: [ObjectIdentifier: URLSessionDataTask] = [:]     // main thread only

    private let session: URLSession = {
        let config = URLSessionConfiguration.default
        config.timeoutIntervalForRequest = 120             // a 50 km analysis takes up to 30 s
        config.httpMaximumConnectionsPerHost = 12          // map tiles
        config.urlCache = URLCache(memoryCapacity: 32 << 20, diskCapacity: 512 << 20)
        return URLSession(configuration: config)
    }()

    func webView(_ webView: WKWebView, start task: WKURLSchemeTask) {
        guard let url = task.request.url else { return task.didFailWithError(URLError(.badURL)) }
        if url.path.hasPrefix("/api/") {
            forward(task, url: url)
        } else {
            serveFile(task, url: url)
        }
    }

    func webView(_ webView: WKWebView, stop task: WKURLSchemeTask) {
        running.removeValue(forKey: ObjectIdentifier(task))?.cancel()
    }

    private func serveFile(_ task: WKURLSchemeTask, url: URL) {
        let path = url.path.isEmpty || url.path == "/" ? "index.html" : String(url.path.dropFirst())
        let file = root.appendingPathComponent(path).standardizedFileURL
        guard file.path.hasPrefix(root.path + "/"), let data = try? Data(contentsOf: file) else {
            respond(task, url: url, status: 404, headers: [:], data: Data())
            return
        }
        let type = UTType(filenameExtension: file.pathExtension)?.preferredMIMEType ?? "application/octet-stream"
        let isText = type.hasPrefix("text/") || type.hasSuffix("javascript")
        respond(task, url: url, status: 200,
                headers: ["Content-Type": isText ? "\(type); charset=utf-8" : type, "Cache-Control": "no-cache"],
                data: data)
    }

    private func forward(_ task: WKURLSchemeTask, url: URL) {
        let parts = URLComponents(url: url, resolvingAgainstBaseURL: false)
        guard let target = Server.url(path: parts?.percentEncodedPath ?? "", query: parts?.percentEncodedQuery) else {
            return task.didFailWithError(URLError(.badURL))
        }
        var request = URLRequest(url: target)
        request.httpMethod = task.request.httpMethod
        request.httpBody = task.request.httpBody
        if request.httpBody == nil { request.httpBodyStream = task.request.httpBodyStream }
        for name in ["Accept", "Content-Type"] {
            request.setValue(task.request.value(forHTTPHeaderField: name), forHTTPHeaderField: name)
        }

        let id = ObjectIdentifier(task)
        let dataTask = session.dataTask(with: request) { [weak self] data, response, error in
            DispatchQueue.main.async {
                // Not in the list any more: the page cancelled, the task must not be touched
                guard let self, self.running.removeValue(forKey: id) != nil else { return }
                guard let response = response as? HTTPURLResponse else {
                    return task.didFailWithError(error ?? URLError(.badServerResponse))
                }
                var headers: [String: String] = [:]
                for name in ["Content-Type", "Cache-Control"] {
                    headers[name] = response.value(forHTTPHeaderField: name)
                }
                self.respond(task, url: url, status: response.statusCode, headers: headers, data: data ?? Data())
            }
        }
        running[id] = dataTask
        dataTask.resume()
    }

    private func respond(_ task: WKURLSchemeTask, url: URL, status: Int, headers: [String: String], data: Data) {
        var headers = headers
        headers["Content-Length"] = String(data.count)
        // The map's worker has an opaque origin and loads the border labels from here
        headers["Access-Control-Allow-Origin"] = "*"
        task.didReceive(HTTPURLResponse(url: url, statusCode: status, httpVersion: "HTTP/1.1", headerFields: headers)!)
        task.didReceive(data)
        task.didFinish()
    }
}
