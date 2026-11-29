import SwiftUI

/// Rappels d’Orbis dans la fenêtre de la cloche (demande de Sylvian, 29/11/2026) : ceux des
/// collaborateurs cochés sur la ligne « Rappels : » de ce téléphone dans Orbis (Réglages ›
/// Téléphones), lus dans le paquet chiffré des Chiffres (clé « rappels »). Ajouter, « Fait » et
/// « ⏰ 15 min » partent vers Orbis en courrier scellé (genre « rappel »), par la boîte aux lettres
/// d’Orbismini et le relais du PC. Format : consigne-rappels-dans-l-app.md.
struct Rappel: Identifiable, Equatable {
    let id: String
    let qui: String
    let text: String
    let due: Date?
    var pending: String? = nil   // changement fait sur ce téléphone, pas encore revenu d’Orbis

    func late(_ now: Date = Date()) -> Bool { due.map { $0 <= now } ?? false }

    /// Ordre de la cloche : échéances d’abord (la plus proche en tête), puis les rappels sans date.
    static func order(_ a: Rappel, _ b: Rappel) -> Bool {
        switch (a.due, b.due) {
        case let (x?, y?): return x < y
        case (.some, .none): return true
        case (.none, .some): return false
        default: return false
        }
    }
}

/// Changement fait sur le téléphone, gardé jusqu’à ce qu’Orbis le montre (ou 2 jours).
struct RappelEnvoi: Codable, Identifiable, Equatable {
    let id: String            // id du courrier ; pour un ajout, aussi celui du rappel dans Orbis
    let op: String            // ajout, fait, reporter
    let qui: String
    let rid: String?
    let text: String?
    let due: String?
    let created: Date
    var packets: [String: String]
    var state: String         // attente, nouveau…, range
    var rangedAt: Date? = nil // rangé par un PC : Orbis l'a appliqué… ou refusé (journal d'Orbis)
}

enum RappelDate {
    /// Heure du poste d’Orbis (Paris) : « 2026-11-29T09:30 ».
    static let formatter: DateFormatter = {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.timeZone = Fmt.paris
        f.dateFormat = "yyyy-MM-dd'T'HH:mm"
        return f
    }()

    static func parse(_ s: String?) -> Date? { s.flatMap { formatter.date(from: $0) } }
    static func text(_ d: Date) -> String { formatter.string(from: d) }
}

@MainActor
final class RappelsModel: ObservableObject {
    static let shared = RappelsModel()

    @Published private(set) var items: [Rappel] = []
    @Published private(set) var qui: [String] = []
    @Published private(set) var known = false
    @Published private(set) var sending: [RappelEnvoi] = []
    @Published var message: String?

    private static let cacheKey = "rappels"
    private static let sendingKey = "rappels-envois"

    init() { restore() }

    /// Ce que montre la cloche : la liste d’Orbis, avec les changements en route.
    var shown: [Rappel] {
        var list = items
        for s in sending {
            switch s.op {
            case "ajout":
                if !list.contains(where: { $0.id == s.id }) {
                    list.append(Rappel(id: s.id, qui: s.qui, text: s.text ?? "", due: RappelDate.parse(s.due), pending: "en route vers Orbis"))
                }
            case "fait":
                list.removeAll { $0.id == s.rid }
            case "reporter":
                if let i = list.firstIndex(where: { $0.id == s.rid }) {
                    list[i] = Rappel(id: list[i].id, qui: list[i].qui, text: list[i].text, due: RappelDate.parse(s.due), pending: "reporté, en route")
                }
            default:
                break
            }
        }
        return list.sorted(by: Rappel.order)
    }

    // MARK: - Lecture du paquet d’Orbis

    func load() async {
        guard !Config.isDemo, let j = Jumelage.current else { return }
        var secrets: [String: Data] = [:]
        for l in j.liens.values {
            if let s = Data(base64Encoded: l.secret) { secrets[Courrier.box(s)] = s }
        }
        guard !secrets.isEmpty else { return }
        let client = APIClient.app
        let req = client.request("/api/chiffres", query: [URLQueryItem(name: "boxes", value: secrets.keys.sorted().joined(separator: ","))])
        do {
            let (data, http) = try await client.send(req)
            if http.statusCode == 401 { return AppModel.shared.needLogin() }
            guard http.statusCode == 200 else { throw APIError.server(http.statusCode, APIClient.message(data)) }
            let got = ((try? JSONSerialization.jsonObject(with: data)) as? [String: Any])?["boxes"] as? [String: String] ?? [:]
            var best: [String: Any]?
            var bestAt = ""
            for (box, text) in got {
                guard let secret = secrets[box], let blob = Data(base64Encoded: text),
                      let d = Courrier.openFigures(blob, secret: secret), (d["format"] as? Int) == 1 else { continue }
                let at = d["at"] as? String ?? ""
                if best == nil || at > bestAt { (best, bestAt) = (d, at) }
            }
            // Rien reçu (Orbismini redémarré, PC éteint depuis longtemps) : on garde ce qu’on a.
            if let best {
                let block = best["rappels"] as? [String: Any]
                apply(block, at: DateParser.parse(bestAt))
                SharedStore.defaults.set(block.flatMap { try? JSONSerialization.data(withJSONObject: $0) }, forKey: Self.cacheKey)
            }
            message = nil
        } catch {
            message = "Rappels non actualisés : " + error.localizedDescription
        }
        await follow()
    }

    private func restore() {
        if let data = SharedStore.defaults.data(forKey: Self.cacheKey),
           let block = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] {
            apply(block)
        }
        if let data = SharedStore.defaults.data(forKey: Self.sendingKey),
           let list = try? JSONDecoder().decode([RappelEnvoi].self, from: data) {
            sending = list
        }
    }

    /// at : heure du paquet d’Orbis ; un changement rangé bien avant n’est plus « en route » (refusé
    /// par Orbis s’il n’apparaît pas : collaborateur pas coché, rappel supprimé…).
    func apply(_ block: [String: Any]?, at: Date? = nil) {
        guard let block else {
            (known, items, qui) = (false, [], [])
            return
        }
        known = true
        qui = (block["qui"] as? [String] ?? []).filter { !$0.isEmpty }
        items = (block["items"] as? [[String: Any]] ?? []).compactMap { r in
            guard let id = r["id"] as? String, let text = r["text"] as? String else { return nil }
            return Rappel(id: id, qui: r["qui"] as? String ?? "", text: text, due: RappelDate.parse(r["due"] as? String))
        }
        // Refus annoncés par Orbis (facultatif) : [{id du courrier, raison}].
        let refused = Dictionary((block["refus"] as? [[String: Any]] ?? []).compactMap { r -> (String, String)? in
            guard let id = r["id"] as? String else { return nil }
            return (id, r["raison"] as? String ?? "changement refusé")
        }, uniquingKeysWith: { a, _ in a })
        if let reason = sending.compactMap({ refused[$0.id] }).first { message = "Orbis a refusé : " + reason }
        // Changements qu’Orbis montre déjà, refusés, ou trop vieux : oubliés.
        let old = Date().addingTimeInterval(-2 * 86400)
        sending.removeAll { s in
            if s.created < old || refused[s.id] != nil { return true }
            if let ranged = s.rangedAt, let at, at > ranged.addingTimeInterval(180) { return true }
            switch s.op {
            case "ajout": return items.contains { $0.id == s.id }
            case "fait": return !items.contains { $0.id == s.rid }
            case "reporter":
                guard let r = items.first(where: { $0.id == s.rid }) else { return true }
                return r.due.map(RappelDate.text) == s.due
            default: return true
            }
        }
        keepSending()
    }

    // MARK: - Changements vers Orbis

    func add(text: String, due: Date?, qui: String) async -> Bool {
        let text = String(text.trimmingCharacters(in: .whitespacesAndNewlines).prefix(500))
        guard !text.isEmpty else { message = "Écris le rappel."; return false }
        return await send(op: "ajout", qui: qui, rid: nil, text: text, due: due.map(RappelDate.text))
    }

    func done(_ r: Rappel) async { await act("fait", rid: r.id, qui: r.qui) }

    func snooze(_ r: Rappel) async { await act("reporter", rid: r.id, qui: r.qui) }

    /// « fait », ou « reporter » : 15 minutes à partir de maintenant, comme dans Orbis. Aussi appelé
    /// par les boutons de la notification, application fermée.
    func act(_ op: String, rid: String, qui: String) async {
        let due = op == "reporter" ? RappelDate.text(Date().addingTimeInterval(15 * 60)) : nil
        _ = await send(op: op, qui: qui, rid: rid, text: nil, due: due)
    }

    private func send(op: String, qui: String, rid: String?, text: String?, due: String?) async -> Bool {
        guard let j = Jumelage.current else {
            message = "Ce téléphone n’est jumelé à aucun PC : jumelle-le dans la page Ticket."
            return false
        }
        var data: [String: Any] = ["op": op, "qui": qui, "at": DateParser.iso(), "phoneName": j.phoneName]
        if let rid { data["rid"] = rid }
        if let text { data["text"] = text }
        if op != "fait" { data["due"] = due ?? NSNull() }
        do {
            let json = String(data: try JSONSerialization.data(withJSONObject: data, options: [.sortedKeys]), encoding: .utf8) ?? ""
            let made = try Courrier.make(genre: "rappel", data: json, jumelage: j, phone: Secrets.deviceID)
            var envoi = RappelEnvoi(id: made.id, op: op, qui: qui, rid: rid, text: text, due: due, created: Date(),
                                    packets: made.packets, state: "attente")
            sending.append(envoi)
            keepSending()
            envoi.state = (try? await deliver(envoi)) ?? "attente"
            update(envoi)
            message = nil
            return true
        } catch {
            message = "Envoi impossible : " + error.localizedDescription
            return false
        }
    }

    private func deliver(_ e: RappelEnvoi) async throws -> String {
        let body = try JSONSerialization.data(withJSONObject: ["id": e.id, "packets": e.packets])
        let client = APIClient.app
        let (data, http) = try await client.send(client.request("/api/tickets", method: "POST", json: body,
                                                                headers: ["X-Appareil": Secrets.deviceID]))
        guard http.statusCode == 200 else { throw APIError.server(http.statusCode, APIClient.message(data)) }
        return ((try? JSONSerialization.jsonObject(with: data)) as? [String: Any])?["state"] as? String ?? "nouveau"
    }

    /// Changements pas encore rangés par un PC : état demandé ; inconnu d’Orbismini (redémarré) : renvoyé.
    private func follow() async {
        let open = sending.filter { $0.state != "range" }
        guard !open.isEmpty else { return }
        let client = APIClient.app
        let req = client.request("/api/tickets/etat", query: [URLQueryItem(name: "ids", value: open.map(\.id).joined(separator: ","))],
                                 headers: ["X-Appareil": Secrets.deviceID])
        guard let got = try? await client.send(req), got.1.statusCode == 200 else { return }
        let states = ((try? JSONSerialization.jsonObject(with: got.0)) as? [String: Any])?["states"] as? [String: String] ?? [:]
        for var e in open {
            let state = states[e.id] ?? "inconnu"
            e.state = state == "inconnu" ? ((try? await deliver(e)) ?? e.state) : state
            if e.state == "range" {
                e.packets = [:]
                if e.rangedAt == nil { e.rangedAt = Date() }
            }
            update(e)
        }
    }

    private func update(_ e: RappelEnvoi) {
        if let i = sending.firstIndex(where: { $0.id == e.id }) { sending[i] = e }
        keepSending()
    }

    private func keepSending() {
        SharedStore.defaults.set(try? JSONEncoder().encode(sending), forKey: Self.sendingKey)
    }
}

// MARK: - Cadre « Rappels » (fenêtre de la cloche)

/// Les fenêtres (nouveau rappel, choix Fait / 15 min) sont posées sur toute la fenêtre de la cloche
/// (RappelsPresentation), jamais sur une ligne : SwiftUI refermait sinon « Nouveau rappel », et la
/// cloche avec, dès que la liste se redessinait (vu par Sylvian, 29/11/2026).
struct RappelsSection: View {
    @ObservedObject var model: RappelsModel
    @Binding var adding: Bool
    @Binding var chosen: Rappel?

    var body: some View {
        if model.known {
            Section {
                let list = model.shown
                if list.isEmpty {
                    Text("Aucun rappel en cours.").foregroundStyle(Theme.muted)
                }
                ForEach(list) { r in
                    Button { chosen = r } label: { row(r) }
                        .buttonStyle(.plain)
                        .swipeActions(edge: .trailing, allowsFullSwipe: true) {
                            Button("Fait") { Task { await model.done(r) } }.tint(Theme.up)
                            Button("15 min") { Task { await model.snooze(r) } }.tint(.orange)
                        }
                }
                Button { adding = true } label: { Label("Ajouter un rappel", systemImage: "plus") }
                if let m = model.message {
                    Text(m).font(.footnote).foregroundStyle(Theme.down)
                }
            } header: {
                Text("Rappels")
            } footer: {
                Text("Les rappels d’Orbis" + (model.qui.isEmpty ? "" : " de " + model.qui.joined(separator: ", "))
                     + ". Touche un rappel pour le marquer fait ou le reporter de 15 minutes.")
            }
        }
    }

    private func row(_ r: Rappel) -> some View {
        VStack(alignment: .leading, spacing: 3) {
            Text(r.text).font(.subheadline).foregroundStyle(Theme.text)
            HStack(spacing: 6) {
                if let due = r.due {
                    Label(Fmt.dayTime(due), systemImage: r.late() ? "bell.badge.fill" : "clock")
                        .foregroundStyle(r.late() ? Color.orange : Theme.muted)
                } else {
                    Text("Sans date").foregroundStyle(Theme.muted)
                }
                if model.qui.count > 1 { Text("· " + r.qui).foregroundStyle(Theme.muted) }
                if let p = r.pending { Text("· " + p).foregroundStyle(Theme.muted).italic() }
            }
            .font(.caption)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .contentShape(Rectangle())
    }
}

struct RappelsPresentation: ViewModifier {
    @ObservedObject var model: RappelsModel
    @Binding var adding: Bool
    @Binding var chosen: Rappel?

    func body(content: Content) -> some View {
        content
            .confirmationDialog(chosen?.text ?? "", isPresented: Binding(get: { chosen != nil }, set: { if !$0 { chosen = nil } }),
                                titleVisibility: .visible, presenting: chosen) { r in
                Button("Fait") { Task { await model.done(r) } }
                Button("⏰ Dans 15 minutes") { Task { await model.snooze(r) } }
                Button("Annuler", role: .cancel) {}
            }
            .sheet(isPresented: $adding) { NavigationStack { RappelForm(model: model) } }
    }
}

struct RappelForm: View {
    @ObservedObject var model: RappelsModel
    @Environment(\.dismiss) private var dismiss
    @State private var text = ""
    @State private var withDue = true
    @State private var due = Date().addingTimeInterval(3600)
    @State private var qui = ""
    @State private var busy = false

    var body: some View {
        Form {
            Section {
                TextField("Rappel (ex. rappeler M. Dupont)", text: $text, axis: .vertical)
                    .lineLimit(2...6)
            }
            Section {
                Toggle("Échéance", isOn: $withDue)
                if withDue {
                    DatePicker("Le", selection: $due, in: Date()..., displayedComponents: [.date, .hourAndMinute])
                        .environment(\.locale, Fmt.fr)
                }
            } footer: {
                Text("À l’échéance, Orbis et ce téléphone préviennent par une notification.")
            }
            if model.qui.count > 1 {
                Section {
                    Picker("Pour", selection: $qui) {
                        ForEach(model.qui, id: \.self) { Text($0).tag($0) }
                    }
                }
            }
            if let m = model.message {
                Text(m).font(.footnote).foregroundStyle(Theme.down)
            }
        }
        .orbisminiBackground()
        .navigationTitle("Nouveau rappel")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .cancellationAction) { Button("Annuler") { dismiss() } }
            ToolbarItem(placement: .confirmationAction) {
                Button("Ajouter") {
                    busy = true
                    Task {
                        let ok = await model.add(text: text, due: withDue ? due : nil, qui: qui.isEmpty ? (model.qui.first ?? "") : qui)
                        busy = false
                        if ok { dismiss() }
                    }
                }
                .disabled(busy || text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            }
        }
        .onAppear { if qui.isEmpty { qui = model.qui.first ?? "" } }
    }
}
