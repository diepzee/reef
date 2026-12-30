import XCTest

final class PackagingTests: XCTestCase {
    func testShareExtensionIsEmbeddedWithCorrectEntryPoint() throws {
        let plugins = try XCTUnwrap(Bundle.main.builtInPlugInsURL)
        let bundle = try XCTUnwrap(Bundle(url: plugins.appendingPathComponent("ReefShare.appex")))
        let metadata = try XCTUnwrap(bundle.infoDictionary?["NSExtension"] as? [String: Any])
        XCTAssertEqual(metadata["NSExtensionPointIdentifier"] as? String, "com.apple.share-services")
        XCTAssertEqual(metadata["NSExtensionPrincipalClass"] as? String, "ReefShare.ShareViewController")
        XCTAssertEqual(bundle.bundleIdentifier, "me.reefwith.ios.development.share")
    }
}
