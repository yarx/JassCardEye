import Foundation

/// The three approaches of the thesis. Only C is pursued and shipped: a release bundles exactly one
/// variant, `c`. A and B stay here and remain trainable; with their models bundled they are
/// selectable at runtime.
///
///   C  one detector per deck, which knows that deck's cards only: boxes and labels in a single pass.
///   A  one classifier over the whole framing square: a label, no localisation.
///   B  two stages: a locator finds the card, a classifier reads the rectified crop.
enum RecognitionVariant: String, CaseIterable, Identifiable, Sendable {
    case c, a, b

    var id: String { rawValue }

    var displayName: String {
        switch self {
        case .c: return "C · Detektor"
        case .a: return "A · Klassifikation"
        case .b: return "B · Zweistufig"
        }
    }

    /// The compiled model(s) this variant needs in the bundle to read `deck`, by base name
    /// (`JassCardEye-<name>.mlmodelc`). C has one model per deck; A and B read every deck with the same
    /// ones, and B is the only one that needs two at once.
    func requiredModels(for deck: JassDeck) -> [String] {
        switch self {
        case .c: return ["c-\(deck.rawValue)"]
        case .a: return ["a"]
        case .b: return ["b1", "b2"]
        }
    }
}

/// What is actually in the app bundle. Xcode compiles every bundled `.mlpackage` to a `.mlmodelc`,
/// so which variants can run is decided at launch from the files present - a variant whose models
/// were never exported simply does not appear in the picker.
enum ModelCatalog {
    private static let prefix = "JassCardEye-"

    /// Base names of every bundled model, e.g. `["c-french", "c-german"]`.
    static func bundledModelNames() -> Set<String> {
        let urls = Bundle.main.urls(forResourcesWithExtension: "mlmodelc", subdirectory: nil) ?? []
        return Set(urls.compactMap { url in
            let name = url.deletingPathExtension().lastPathComponent   // "JassCardEye-c-french"
            guard name.hasPrefix(prefix) else { return nil }
            return String(name.dropFirst(prefix.count))
        })
    }

    /// Variants that can read at least one deck, in the fixed order C, A, B. A deck whose model is
    /// missing does not hide the variant: the session says so, rather than running another model.
    static func availableVariants() -> [RecognitionVariant] {
        let present = bundledModelNames()
        return RecognitionVariant.allCases.filter { variant in
            JassDeck.allCases.contains { variant.requiredModels(for: $0).allSatisfy(present.contains) }
        }
    }

    static func modelURL(_ name: String) -> URL? {
        Bundle.main.url(forResource: "\(prefix)\(name)", withExtension: "mlmodelc")
    }

    enum CatalogError: LocalizedError {
        case missingModel(String)
        var errorDescription: String? {
            switch self { case .missingModel(let n): return "Modell '\(n)' fehlt im Bundle." }
        }
    }

    /// Builds the recogniser of a variant for a deck, loading its model(s) from the bundle. Throws when a
    /// model is missing or fails to load, so the caller can show why there is no recognition.
    static func makeRecognizer(_ variant: RecognitionVariant, for deck: JassDeck) throws -> CardRecognizer {
        let urls = try variant.requiredModels(for: deck).map { name in
            guard let url = modelURL(name) else { throw CatalogError.missingModel(name) }
            return url
        }
        switch variant {
        case .c: return try DetectorRecognizer(modelURL: urls[0])
        case .a: return try ClassifierRecognizer(modelURL: urls[0])
        case .b: return try TwoStageRecognizer(locatorURL: urls[0], classifierURL: urls[1])
        }
    }
}
