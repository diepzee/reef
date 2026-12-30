import Foundation
import Testing
@testable import ReefCore

@Test func acceptsSecureOrigins() throws {
    #expect(try ServiceOrigin("https://reefwith.me").url.host == "reefwith.me")
    #expect(try ServiceOrigin("https://example.test:8443/").url.port == 8443)
}

@Test(arguments: ["http://example.test", "file:///private/data", "https://user:secret@example.test", "https://example.test?token=secret", "https://example.test/#secret", "https://example.test/api", "relative/path", "https://"])
func refusesCredentialsAndNonOrigins(_ value: String) {
    #expect(throws: ServiceOrigin.ValidationError.self) { try ServiceOrigin(value) }
}
