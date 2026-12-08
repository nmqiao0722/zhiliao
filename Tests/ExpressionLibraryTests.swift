import XCTest
@testable import ZhiliaoMobile

final class ExpressionLibraryTests: XCTestCase {
    private func row(_ id: String, peer: String, scope: String = "peer", rewrite: [String] = ["我认可的说法"],
                     enabled: Bool? = true, approved: Bool = true, created: Double = 1) -> CicadaFeedback {
        var value = CicadaFeedback(id: id, peer: peer, tag: "good", rewrite: rewrite, scope: scope,
                                   approved: approved, createdAt: created, revision: 1)
        value.enabled = enabled
        return value
    }

    func testContactFilterIncludesExplicitGeneralExamplesButNotAnotherPersonsPrivateExamples() {
        let data = [row("a", peer: "alice"), row("b", peer: "bob"), row("g", peer: "bob", scope: "general")]
        let selected = ExpressionLibrary.rows(feedback: data, scope: .peer("alice"))
        XCTAssertEqual(Set(selected.map(\.id)), ["a", "g"])
        XCTAssertEqual(ExpressionLibrary.rows(feedback: data, scope: .general).map(\.id), ["g"])
    }

    func testActiveFilterExcludesDisabledUnapprovedAndTagOnlyFeedback() {
        let data = [row("active", peer: "alice"), row("paused", peer: "alice", enabled: false),
                    row("unapproved", peer: "alice", approved: false), row("note", peer: "alice", rewrite: []),
                    row("legacy", peer: "alice", enabled: nil)]
        XCTAssertEqual(Set(ExpressionLibrary.rows(feedback: data, status: .active).map(\.id)), ["active", "legacy"])
        XCTAssertEqual(ExpressionLibrary.rows(feedback: data, status: .disabled).map(\.id), ["paused"])
        XCTAssertEqual(ExpressionLibrary.rows(feedback: data, status: .notes).map(\.id), ["note"])
    }

    func testSearchFindsProvenanceAndPreservesNewestFirstOrder() {
        var first = row("earlier", peer: "alice", created: 1)
        first.sourceIncoming = "这个咖啡店挺好玩"
        var second = row("later", peer: "bob", created: 3)
        second.sourceMessages = ["咖啡不错 下次一起"]
        var other = row("other", peer: "alice", created: 4)
        other.contactName = "模拟 Alice"
        XCTAssertEqual(ExpressionLibrary.rows(feedback: [first, other, second], search: "咖啡").map(\.id), ["later", "earlier"])
        XCTAssertEqual(ExpressionLibrary.rows(feedback: [first, other, second], search: "ALICE").map(\.id), ["other"])
    }
}
