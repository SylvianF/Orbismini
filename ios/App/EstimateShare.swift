import MessageUI
import UIKit
import UniformTypeIdentifiers
import WebKit

/// « Envoyer au client » (Achat/Vente) : la Proposition de rachat d’Orbis (print.js, proposition.py ;
/// à défaut, la fiche imprimable du site faite en PDF ici) ou le Bordereau de précommande d’Orbis
/// (precommande.js, precommande.py ; toujours fait par le serveur).
/// Puis SMS ou e-mail adressé au client (numéro et adresse saisis dans la fenêtre d’impression),
/// ou le partage habituel de l’iPhone.
@MainActor
final class EstimateShare: NSObject {
    static let shared = EstimateShare()

    /// Document envoyé : le site l’indique (« document » du message ; rien = proposition de rachat).
    enum Kind: String {
        case proposition = "", precommande

        var title: String { self == .proposition ? "Proposition de rachat" : "Bordereau de précommande" }
        var subject: String { "Votre " + title.lowercased() }
        var body: String {
            self == .proposition
                ? "Bonjour,\n\nVoici votre proposition de rachat. Les cours de l’or évoluant, elle est valable 2 heures.\n\nÀ bientôt."
                : "Bonjour,\n\nVoici votre bordereau de précommande. Le règlement se fait par virement, aux coordonnées bancaires indiquées en bas du bordereau.\n\nÀ bientôt."
        }
    }

    func send(from web: WKWebView, client: String, phone: String, email: String, serverPDF: Data? = nil,
              kind: Kind = .proposition) {
        guard let host = WebPageTop.of(web) else { return }
        // Sans PDF du serveur, seule la proposition a une fiche imprimable de secours.
        guard let pdf = serverPDF ?? (kind == .proposition ? Self.pdf(from: web) : nil) else { return }
        let name = Self.fileName(client: client, kind: kind)
        var choices: [(String, () -> Void)] = []
        if !phone.isEmpty, MFMessageComposeViewController.canSendText(), MFMessageComposeViewController.canSendAttachments() {
            choices.append(("SMS à " + phone, { self.sms(pdf, name, kind, to: phone, from: host) }))
        }
        if !email.isEmpty, MFMailComposeViewController.canSendMail() {
            choices.append(("E-mail à " + email, { self.mail(pdf, name, kind, to: email, from: host) }))
        }
        choices.append(("Autre (Messages, WhatsApp, AirDrop…)", { self.other(pdf, name, from: host) }))
        if choices.count == 1 { return choices[0].1() }
        let sheet = UIAlertController(title: "Envoyer : " + kind.title.lowercased(), message: client.isEmpty ? nil : client, preferredStyle: .actionSheet)
        for (title, action) in choices {
            sheet.addAction(UIAlertAction(title: title, style: .default) { _ in action() })
        }
        sheet.addAction(UIAlertAction(title: "Annuler", style: .cancel))
        // Pas d’ancrage : sur iPhone, iOS en ferait une petite bulle en haut de la page (vu par Sylvian).
        host.present(sheet, animated: true)
    }

    // MARK: - PDF

    /// Fiche telle qu’à l’impression (règles @media print de print.css) : A4, marges de 15 mm.
    static func pdf(from web: WKWebView) -> Data {
        let renderer = UIPrintPageRenderer()
        renderer.addPrintFormatter(web.viewPrintFormatter(), startingAtPageAt: 0)
        let paper = CGRect(x: 0, y: 0, width: 595.2, height: 841.8)
        let margin: CGFloat = 42.5
        renderer.setValue(NSValue(cgRect: paper), forKey: "paperRect")
        renderer.setValue(NSValue(cgRect: paper.insetBy(dx: margin, dy: margin)), forKey: "printableRect")
        let data = NSMutableData()
        UIGraphicsBeginPDFContextToData(data, paper, nil)
        renderer.prepare(forDrawingPages: NSRange(location: 0, length: renderer.numberOfPages))
        for page in 0..<renderer.numberOfPages {
            UIGraphicsBeginPDFPage()
            renderer.drawPage(at: page, in: UIGraphicsGetPDFContextBounds())
        }
        UIGraphicsEndPDFContext()
        return data as Data
    }

    static func fileName(client: String, kind: Kind = .proposition, now: Date = Date()) -> String {
        let f = DateFormatter()
        f.locale = Fmt.fr
        f.timeZone = Fmt.paris
        f.dateFormat = "dd-MM-yyyy HH'h'mm"
        let who = client.components(separatedBy: CharacterSet(charactersIn: "/\\:?*\"<>|")).joined()
        return kind.title + (who.isEmpty ? "" : " " + who) + " " + f.string(from: now) + ".pdf"
    }

    // MARK: - Envois

    private func sms(_ pdf: Data, _ name: String, _ kind: Kind, to phone: String, from host: UIViewController) {
        let c = MFMessageComposeViewController()
        c.recipients = [phone]
        c.body = kind.body
        c.addAttachmentData(pdf, typeIdentifier: UTType.pdf.identifier, filename: name)
        c.messageComposeDelegate = self
        host.present(c, animated: true)
    }

    private func mail(_ pdf: Data, _ name: String, _ kind: Kind, to email: String, from host: UIViewController) {
        let c = MFMailComposeViewController()
        c.setToRecipients([email])
        c.setSubject(kind.subject)
        c.setMessageBody(kind.body, isHTML: false)
        c.addAttachmentData(pdf, mimeType: "application/pdf", fileName: name)
        c.mailComposeDelegate = self
        host.present(c, animated: true)
    }

    private func other(_ pdf: Data, _ name: String, from host: UIViewController) {
        let url = FileManager.default.temporaryDirectory.appendingPathComponent(name)
        try? pdf.write(to: url, options: .atomic)
        let share = UIActivityViewController(activityItems: [url], applicationActivities: nil)
        host.present(share, animated: true)
    }
}

extension EstimateShare: MFMessageComposeViewControllerDelegate, MFMailComposeViewControllerDelegate {
    nonisolated func messageComposeViewController(_ controller: MFMessageComposeViewController,
                                                  didFinishWith result: MessageComposeResult) {
        Task { @MainActor in controller.dismiss(animated: true) }
    }

    nonisolated func mailComposeController(_ controller: MFMailComposeViewController,
                                           didFinishWith result: MFMailComposeResult, error: Error?) {
        Task { @MainActor in controller.dismiss(animated: true) }
    }
}

/// Écran du dessus pour présenter une fenêtre depuis une page web.
enum WebPageTop {
    @MainActor
    static func of(_ web: WKWebView) -> UIViewController? {
        guard var top = web.window?.rootViewController else { return nil }
        while let next = top.presentedViewController { top = next }
        return top
    }
}
