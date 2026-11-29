import CryptoKit
import Security
import XCTest
@testable import Orbismini

/// Chiffrement des rappels (Courrier.swift) : mêmes enveloppes que le site et le relais d’Orbiscan.
final class CourrierTests: XCTestCase {
    /// Entiers d’une clé RSA publique PKCS#1 (SEQUENCE { INTEGER n, INTEGER e }).
    private func integers(_ der: Data) -> [Data] {
        let b = [UInt8](der)
        var i = 0
        func length() -> Int {
            let first = Int(b[i])
            i += 1
            if first < 0x80 { return first }
            var n = 0
            for _ in 0..<(first & 0x7F) {
                n = n << 8 | Int(b[i])
                i += 1
            }
            return n
        }
        XCTAssertEqual(b[i], 0x30)
        i += 1
        _ = length()
        var out: [Data] = []
        while i < b.count {
            XCTAssertEqual(b[i], 0x02)
            i += 1
            let l = length()
            out.append(Data(b[i..<(i + l)]))
            i += l
        }
        return out
    }

    func testSealedLetterOpensWithThePrivateKey() throws {
        let attributes: [String: Any] = [kSecAttrKeyType as String: kSecAttrKeyTypeRSA, kSecAttrKeySizeInBits as String: 2048]
        let secretKey = try XCTUnwrap(SecKeyCreateRandomKey(attributes as CFDictionary, nil))
        let publicKey = try XCTUnwrap(SecKeyCopyPublicKey(secretKey))
        let der = try XCTUnwrap(SecKeyCopyExternalRepresentation(publicKey, nil) as Data?)
        let parts = integers(der)
        XCTAssertEqual(parts.count, 2)
        XCTAssertEqual(Courrier.pkcs1(n: parts[0], e: parts[1]), der)
        let rebuilt = try XCTUnwrap(Courrier.publicKey(n: parts[0], e: parts[1]))

        let message = Data("{\"v\":1,\"genre\":\"rappel\"}".utf8)
        let sealed = try Courrier.seal(message, path: "/courrier/c20261129-00", key: rebuilt)
        XCTAssertEqual(sealed.prefix(4), Data("OSC1".utf8))
        let size = Int(sealed[4]) << 8 | Int(sealed[5])
        let wrapped = sealed.subdata(in: 6..<(6 + size))
        let raw = try XCTUnwrap(SecKeyCreateDecryptedData(secretKey, .rsaEncryptionOAEPSHA256, wrapped as CFData, nil) as Data?)
        let rest = sealed.subdata(in: (6 + size)..<sealed.count)
        let box = try AES.GCM.SealedBox(combined: rest)
        let plain = try AES.GCM.open(box, using: SymmetricKey(data: raw), authenticating: Data("/courrier/c20261129-00".utf8))
        XCTAssertEqual(plain, message)
    }

    func testLetterIsSignedLikeTheRelayExpects() throws {
        let attributes: [String: Any] = [kSecAttrKeyType as String: kSecAttrKeyTypeRSA, kSecAttrKeySizeInBits as String: 2048]
        let secretKey = try XCTUnwrap(SecKeyCreateRandomKey(attributes as CFDictionary, nil))
        let der = try XCTUnwrap(SecKeyCopyExternalRepresentation(try XCTUnwrap(SecKeyCopyPublicKey(secretKey)), nil) as Data?)
        let parts = integers(der)
        let url = { (d: Data) in d.base64EncodedString().replacingOccurrences(of: "+", with: "-")
            .replacingOccurrences(of: "/", with: "_").replacingOccurrences(of: "=", with: "") }
        let secret = Data((0..<32).map { UInt8($0) })
        let pairing = Jumelage(liens: ["pc-essai-1": .init(secret: secret.base64EncodedString(), n: url(parts[0]), e: url(parts[1]))],
                               phoneName: "iPhone d’essai")
        let data = "{\"op\":\"ajout\",\"text\":\"Rappeler M. Dupont\"}"
        let made = try Courrier.make(genre: "rappel", data: data, jumelage: pairing, phone: String(repeating: "a", count: 32))
        XCTAssertNotNil(made.id.range(of: "^c[0-9]{8}-[0-9a-f]{20}$", options: .regularExpression))

        let sealed = try XCTUnwrap(Data(base64Encoded: try XCTUnwrap(made.packets["pc-essai-1"])))
        let size = Int(sealed[4]) << 8 | Int(sealed[5])
        let raw = try XCTUnwrap(SecKeyCreateDecryptedData(secretKey, .rsaEncryptionOAEPSHA256,
                                                          sealed.subdata(in: 6..<(6 + size)) as CFData, nil) as Data?)
        let plain = try AES.GCM.open(try AES.GCM.SealedBox(combined: sealed.subdata(in: (6 + size)..<sealed.count)),
                                     using: SymmetricKey(data: raw), authenticating: Data(("/courrier/" + made.id).utf8))
        let payload = try XCTUnwrap(try JSONSerialization.jsonObject(with: plain) as? [String: Any])
        XCTAssertEqual(payload["genre"] as? String, "rappel")
        XCTAssertEqual(payload["data"] as? String, data)
        let digest = Courrier.hex(Data(SHA256.hash(data: Data(data.utf8))))
        let expected = Courrier.hex(Courrier.hmac(secret, "courrier1|rappel|" + made.id + "|" + String(repeating: "a", count: 32) + "|" + digest))
        XCTAssertEqual(payload["mac"] as? String, expected)
    }

    func testFiguresPacketOpens() throws {
        let secret = Data((0..<32).map { UInt8(255 - $0) })
        let box = Courrier.box(secret)
        let key = SymmetricKey(data: Courrier.hmac(secret, "chiffres-cle"))
        let json = Data("{\"format\":1,\"at\":\"2026-11-29T08:00:00Z\",\"cities\":{},\"rappels\":{\"qui\":[\"Sylvian\"],\"items\":[]}}".utf8)
        let sealed = try AES.GCM.seal(json, using: key, authenticating: Data(("chiffres1|" + box).utf8))
        let blob = Data("OSC2".utf8) + (try XCTUnwrap(sealed.combined))
        let d = try XCTUnwrap(Courrier.openFigures(blob, secret: secret))
        XCTAssertEqual((d["rappels"] as? [String: Any])?["qui"] as? [String], ["Sylvian"])
        XCTAssertNil(Courrier.openFigures(blob, secret: Data(repeating: 1, count: 32)))
    }

    @MainActor
    func testRemindersOrderedAndPendingMerged() {
        let model = RappelsModel()
        model.apply(["qui": ["Sylvian"], "items": [
            ["id": "b", "qui": "Sylvian", "text": "Sans date", "due": NSNull()],
            ["id": "a", "qui": "Sylvian", "text": "Plus tard", "due": "2030-01-02T10:00"],
            ["id": "c", "qui": "Sylvian", "text": "Bientôt", "due": "2030-01-01T09:30"],
        ] as [[String: Any]]])
        XCTAssertTrue(model.known)
        XCTAssertEqual(model.shown.map(\.id), ["c", "a", "b"])
        XCTAssertEqual(RappelDate.text(RappelDate.parse("2030-01-01T09:30")!), "2030-01-01T09:30")
        model.apply(nil)
        XCTAssertFalse(model.known)
    }
}
