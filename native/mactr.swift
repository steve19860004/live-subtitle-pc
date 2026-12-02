// mactr：用 macOS 內建的 Apple 翻譯（Translation framework，macOS 26 以上）翻成台灣繁體中文。
//
//   mactr langs    列出各來源語言翻成 zh-Hant-TW 的狀態：每行「語言代碼<TAB>installed|supported」
//   mactr serve    常駐：stdin 每行一個 JSON {"src":"en","text":"..."}，
//                  stdout 每行回一個 JSON {"ok":true,"text":"..."} 或 {"ok":false,"error":"..."}
//
// 結束碼：0 正常、1 用法錯誤、2 系統版本太舊（需要 macOS 26）。
import Foundation
import Translation

let target = Locale.Language(identifier: "zh-Hant-TW")

func emit(_ obj: [String: Any]) {
    if let d = try? JSONSerialization.data(withJSONObject: obj), var s = String(data: d, encoding: .utf8) {
        s += "\n"
        FileHandle.standardOutput.write(s.data(using: .utf8)!)
    }
}

@available(macOS 26.0, *)
func listLanguages() async {
    let avail = LanguageAvailability()
    var seen = Set<String>()
    for lang in await avail.supportedLanguages {
        guard let code = lang.languageCode?.identifier, !seen.contains(code), code != "zh" else { continue }
        seen.insert(code)
        switch await avail.status(from: lang, to: target) {
        case .installed: print("\(code)\tinstalled")
        case .supported: print("\(code)\tsupported")
        default: continue
        }
    }
}

@available(macOS 26.0, *)
func serve() async {
    var sessions: [String: TranslationSession] = [:]
    emit(["ok": true, "ready": true])
    while let line = readLine() {
        guard let data = line.data(using: .utf8),
              let req = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let src = req["src"] as? String, let text = req["text"] as? String else {
            emit(["ok": false, "error": "bad request"])
            continue
        }
        let session: TranslationSession
        if let s = sessions[src] {
            session = s
        } else {
            session = TranslationSession(installedSource: Locale.Language(identifier: src), target: target)
            sessions[src] = session
        }
        do {
            let r = try await session.translate(text)
            emit(["ok": true, "text": r.targetText])
        } catch {
            sessions[src] = nil  // 下次重建（例如剛裝好語言包）
            emit(["ok": false, "error": "\(error)"])
        }
    }
}

@main struct Main {
    static func main() async {
        let args = CommandLine.arguments
        guard #available(macOS 26.0, *) else {
            FileHandle.standardError.write("需要 macOS 26 以上\n".data(using: .utf8)!)
            exit(2)
        }
        switch args.count > 1 ? args[1] : "" {
        case "langs": await listLanguages()
        case "serve": await serve()
        default:
            FileHandle.standardError.write("用法：mactr langs | serve\n".data(using: .utf8)!)
            exit(1)
        }
    }
}
