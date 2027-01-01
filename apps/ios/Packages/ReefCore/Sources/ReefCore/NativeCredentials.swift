import Foundation
import Security

public struct NativeCredentials: Codable, Sendable, Equatable, CustomStringConvertible,
  CustomDebugStringConvertible, CustomReflectable
{
  public let accessToken: String
  public let refreshToken: String
  public let accessExpiresAt: Date
  public let refreshExpiresAt: Date
  public let deviceID: String
  public var description: String { "NativeCredentials(redacted)" }
  public var debugDescription: String { description }
  public var customMirror: Mirror { Mirror(self, children: ["credentials": "redacted"]) }

  public init(
    accessToken: String, refreshToken: String, accessExpiresAt: Date, refreshExpiresAt: Date,
    deviceID: String
  ) {
    self.accessToken = accessToken
    self.refreshToken = refreshToken
    self.accessExpiresAt = accessExpiresAt
    self.refreshExpiresAt = refreshExpiresAt
    self.deviceID = deviceID
  }
}

public protocol CredentialStore: Sendable {
  func load() throws -> NativeCredentials?
  func save(_ value: NativeCredentials) throws
  func clear() throws
}

/// Shared app/extension access is granted by signed entitlements, never preferences.
public struct KeychainCredentialStore: CredentialStore {
  private let origin: ServiceOrigin
  private let accessGroup: String?
  public struct Failure: Error, Sendable { public let status: OSStatus }

  public init(origin: ServiceOrigin, accessGroup: String?) {
    self.origin = origin
    self.accessGroup = accessGroup
  }

  private var query: [String: Any] {
    var value: [String: Any] = [
      kSecClass as String: kSecClassGenericPassword,
      kSecAttrService as String: "me.reefwith.native-session.v1",
      kSecAttrAccount as String: origin.url.absoluteString,
      kSecAttrSynchronizable as String: false,
      kSecUseDataProtectionKeychain as String: true,
    ]
    if let accessGroup { value[kSecAttrAccessGroup as String] = accessGroup }
    return value
  }

  public func load() throws -> NativeCredentials? {
    var request = query
    request[kSecReturnData as String] = true
    request[kSecMatchLimit as String] = kSecMatchLimitOne
    var result: CFTypeRef?
    let status = SecItemCopyMatching(request as CFDictionary, &result)
    if status == errSecItemNotFound { return nil }
    guard status == errSecSuccess, let data = result as? Data else { throw Failure(status: status) }
    return try JSONDecoder().decode(NativeCredentials.self, from: data)
  }

  public func save(_ value: NativeCredentials) throws {
    let attributes: [String: Any] = [
      kSecValueData as String: try JSONEncoder().encode(value),
      kSecAttrAccessible as String: kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly,
    ]
    let status = SecItemUpdate(query as CFDictionary, attributes as CFDictionary)
    if status == errSecItemNotFound {
      let added = SecItemAdd(query.merging(attributes) { _, new in new } as CFDictionary, nil)
      guard added == errSecSuccess else { throw Failure(status: added) }
    } else if status != errSecSuccess {
      throw Failure(status: status)
    }
  }

  public func clear() throws {
    let status = SecItemDelete(query as CFDictionary)
    guard status == errSecSuccess || status == errSecItemNotFound else {
      throw Failure(status: status)
    }
  }
}
