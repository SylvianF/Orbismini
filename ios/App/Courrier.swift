import CryptoKit
import Foundation
import Security

/// Jumelage du téléphone avec les PC d’Orbis, fait dans la page Ticket du site (ticket.js) : secret
/// partagé et clé publique de chaque PC. La page le donne à l’application (pont « jumelage ») ;
/// gardé dans le trousseau. Sert à lire le paquet des Chiffres (rappels) et à sceller les courriers.
struct Jumelage: Codable, Equatable {
    struct Lien: Codable, Equatable {
        var secret: String   // base64
        var n: String        // clé publique RSA du PC (JWK, base64url)
        var e: String
    }

    var liens: [String: Lien]
    var phoneName: String

    static var current: Jumelage? {
        get { Secrets.get(.jumelage).flatMap { try? JSONDecoder().decode(Jumelage.self, from: Data($0.utf8)) } }
        set {
            let text = newValue.flatMap { try? JSONEncoder().encode($0) }.flatMap { String(data: $0, encoding: .utf8) }
            Secrets.set(.jumelage, text)
        }
    }

    /// Message de la page : {links: {pc: {secret, key: {n, e}}}, phoneName} ; nil sans PC jumelé.
    init?(message body: Any) {
        guard let body = body as? [String: Any], let links = body["links"] as? [String: Any] else { return nil }
        var liens: [String: Lien] = [:]
        for (pc, value) in links {
            guard let l = value as? [String: Any], let secret = l["secret"] as? String,
                  let key = l["key"] as? [String: Any], let n = key["n"] as? String, let e = key["e"] as? String,
                  Data(base64Encoded: secret) != nil, pc.count <= 64 else { continue }
            liens[pc] = Lien(secret: secret, n: n, e: e)
        }
        guard !liens.isEmpty else { return nil }
        self.liens = liens
        phoneName = String((body["phoneName"] as? String ?? "").prefix(40))
    }

    init(liens: [String: Lien], phoneName: String) {
        self.liens = liens
        self.phoneName = phoneName
    }
}

/// Chiffrement partagé avec le site (ticket.js, chiffres.js) et le relais d’Orbiscan.
enum Courrier {
    enum Failure: Error { case key, seal }

    static func hex(_ d: Data) -> String { d.map { String(format: "%02x", $0) }.joined() }

    static func base64URL(_ s: String) -> Data? {
        var t = s.replacingOccurrences(of: "-", with: "+").replacingOccurrences(of: "_", with: "/")
        while t.count % 4 != 0 { t += "=" }
        return Data(base64Encoded: t)
    }

    static func hmac(_ secret: Data, _ text: String) -> Data {
        Data(HMAC<SHA256>.authenticationCode(for: Data(text.utf8), using: SymmetricKey(data: secret)))
    }

    // MARK: - Paquet des Chiffres (Orbis → téléphone) : OSC2 | iv (12) | chiffré + étiquette

    /// Boîte de ce PC sur Orbismini (même calcul que chiffres.js et le relais).
    static func box(_ secret: Data) -> String { hex(hmac(secret, "chiffres-boite")) }

    static func openFigures(_ blob: Data, secret: Data) -> [String: Any]? {
        guard blob.count > 4 + 12 + 16, blob.prefix(4) == Data("OSC2".utf8) else { return nil }
        let key = SymmetricKey(data: hmac(secret, "chiffres-cle"))
        let aad = Data(("chiffres1|" + box(secret)).utf8)
        guard let sealed = try? AES.GCM.SealedBox(combined: Data(blob.dropFirst(4))),
              let plain = try? AES.GCM.open(sealed, using: key, authenticating: aad) else { return nil }
        return (try? JSONSerialization.jsonObject(with: plain)) as? [String: Any]
    }

    // MARK: - Courrier (téléphone → PC) : OSC1 | taille | clé AES enveloppée (RSA-OAEP-256) | iv | chiffré

    /// Clé publique RSA à partir du module et de l’exposant (JWK) : RSAPublicKey PKCS#1 en DER.
    static func publicKey(n: Data, e: Data) -> SecKey? {
        let der = pkcs1(n: n, e: e)
        let bits = trimmed(n).count * 8
        let attributes: [String: Any] = [
            kSecAttrKeyType as String: kSecAttrKeyTypeRSA,
            kSecAttrKeyClass as String: kSecAttrKeyClassPublic,
            kSecAttrKeySizeInBits as String: bits,
        ]
        return SecKeyCreateWithData(der as CFData, attributes as CFDictionary, nil)
    }

    static func pkcs1(n: Data, e: Data) -> Data {
        let body = integer(n) + integer(e)
        return Data([0x30]) + length(body.count) + body
    }

    private static func trimmed(_ d: Data) -> [UInt8] {
        var b = [UInt8](d)
        while b.count > 1, b[0] == 0 { b.removeFirst() }
        return b
    }

    private static func integer(_ d: Data) -> Data {
        var b = trimmed(d)
        if let first = b.first, first & 0x80 != 0 { b.insert(0, at: 0) }
        return Data([0x02]) + length(b.count) + Data(b)
    }

    private static func length(_ count: Int) -> Data {
        if count < 0x80 { return Data([UInt8(count)]) }
        var bytes: [UInt8] = []
        var v = count
        while v > 0 {
            bytes.insert(UInt8(v & 0xFF), at: 0)
            v >>= 8
        }
        return Data([0x80 | UInt8(bytes.count)] + bytes)
    }

    static func seal(_ data: Data, path: String, key: SecKey) throws -> Data {
        let aes = SymmetricKey(size: .bits256)
        let raw = aes.withUnsafeBytes { Data($0) }
        guard let wrapped = SecKeyCreateEncryptedData(key, .rsaEncryptionOAEPSHA256, raw as CFData, nil) as Data? else {
            throw Failure.seal
        }
        let box = try AES.GCM.seal(data, using: aes, nonce: AES.GCM.Nonce(), authenticating: Data(path.utf8))
        var out = Data("OSC1".utf8)
        out.append(contentsOf: [UInt8(wrapped.count >> 8), UInt8(wrapped.count & 0xFF)])
        out.append(wrapped)
        box.nonce.withUnsafeBytes { out.append(contentsOf: $0) }
        out.append(box.ciphertext)
        out.append(box.tag)
        return out
    }

    /// Courrier générique (consigne-rappels-dans-l-app.md) : id « c<AAAAMMJJ>-<20 hex> », chemin
    /// scellé « /courrier/<id> », signé avec le secret de chaque PC :
    /// mac = HMAC(secret, "courrier1|genre|id|phone|sha256(data)"). Renvoie l’id et un paquet par PC.
    static func make(genre: String, data: String, jumelage: Jumelage, phone: String,
                     now: Date = Date()) throws -> (id: String, packets: [String: String]) {
        let day = DateFormatter()
        day.locale = Locale(identifier: "en_US_POSIX")
        day.timeZone = TimeZone(identifier: "UTC")
        day.dateFormat = "yyyyMMdd"
        var random = [UInt8](repeating: 0, count: 10)
        _ = SecRandomCopyBytes(kSecRandomDefault, random.count, &random)
        let id = "c" + day.string(from: now) + "-" + hex(Data(random))
        let digest = hex(Data(SHA256.hash(data: Data(data.utf8))))
        var packets: [String: String] = [:]
        for (pc, link) in jumelage.liens {
            guard let secret = Data(base64Encoded: link.secret), let n = base64URL(link.n), let e = base64URL(link.e),
                  let key = publicKey(n: n, e: e) else { continue }
            let mac = hex(hmac(secret, ["courrier1", genre, id, phone, digest].joined(separator: "|")))
            let payload: [String: Any] = ["v": 1, "genre": genre, "id": id, "phone": phone, "data": data, "mac": mac]
            let json = try JSONSerialization.data(withJSONObject: payload)
            packets[pc] = try seal(json, path: "/courrier/" + id, key: key).base64EncodedString()
        }
        guard !packets.isEmpty else { throw Failure.key }
        return (id, packets)
    }
}
