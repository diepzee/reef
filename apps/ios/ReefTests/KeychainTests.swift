import ReefCore
import XCTest

final class KeychainTests: XCTestCase {
  func testCredentialSurvivesNewStoreInstanceAndIsDeleted() throws {
    // Isolated synthetic account; never reads or overwrites the user's service entry.
    let origin = try ServiceOrigin("https://\(UUID().uuidString.lowercased()).example.test")
    let group = try XCTUnwrap(
      Bundle.main.object(forInfoDictionaryKey: "ReefKeychainAccessGroup") as? String)
    let store = KeychainCredentialStore(origin: origin, accessGroup: group)
    defer { try? store.clear() }
    XCTAssertNil(try store.load())
    let value = NativeCredentials(
      accessToken: "synthetic-access", refreshToken: "synthetic-refresh",
      accessExpiresAt: Date(timeIntervalSince1970: 100),
      refreshExpiresAt: Date(timeIntervalSince1970: 200), deviceID: "synthetic-device")
    try store.save(value)
    let reopened = KeychainCredentialStore(origin: origin, accessGroup: group)
    XCTAssertEqual(try reopened.load(), value)
    try reopened.clear()
    XCTAssertNil(try store.load())
  }
}
