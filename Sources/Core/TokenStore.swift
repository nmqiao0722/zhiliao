import Foundation
import Security

protocol CloudTokenStoring {
    func save(_ token: String) throws
    func remove() throws
}

/// A separate keychain item for this mobile app; never reads another app's credentials.
struct KeychainTokenStore: CloudTokenStoring {
    private let service = "cn.zhiliao.public.preview.control"
    private let account = "explicit-cloud-connection"

    func save(_ token: String) throws {
        let query = itemQuery
        let updates: [String: Any] = [kSecValueData as String: Data(token.utf8)]
        let status = SecItemUpdate(query as CFDictionary, updates as CFDictionary)
        if status == errSecItemNotFound {
            var item = query
            item[kSecValueData as String] = Data(token.utf8)
            item[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
            guard SecItemAdd(item as CFDictionary, nil) == errSecSuccess else { throw CloudFailure.keychain }
        } else if status != errSecSuccess {
            throw CloudFailure.keychain
        }
    }

    func remove() throws {
        let status = SecItemDelete(itemQuery as CFDictionary)
        guard status == errSecSuccess || status == errSecItemNotFound else { throw CloudFailure.keychain }
    }

    private var itemQuery: [String: Any] {
        [kSecClass as String: kSecClassGenericPassword,
         kSecAttrService as String: service,
         kSecAttrAccount as String: account]
    }
}
