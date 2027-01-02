import Foundation
import XCTest
#if canImport(Metal) && os(macOS)
import Metal
#endif

/// The app shares one generated library between two differently sized paint tables.
final class AtelierMaterialTests: XCTestCase {
    private let project = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()

    private func shader() throws -> String {
        try String(contentsOf: project.appendingPathComponent("Paddock/UI/Atelier.metal"), encoding: .utf8)
    }

    func testGeneratedLibraryUsesTheLoadedEdition() throws {
        let source = try shader()
        let compact = source.filter { !$0.isWhitespace }
        let foils = compact.components(separatedBy: "printedSpoke(sheet,float3(").count - 1
        XCTAssertEqual(foils, 20, "The W17 has a finite set of mirrored transfers")
        for token in ["constantfloatatelierTeam[[function_constant(0)]]",
                      "constantboolatelierTrack[[function_constant(1)]]",
                      "floatteam=atelierTeam;",
                      "if(atelierTrack&&painted)",
                      "boolbahrain=IS_TRACK&&settings.x==9.25;",
                      "floatink=coverFoil(p)",
                      "printedSpoke(sheet,float3(1386.,-457.,14.))",
                      "#defineFILM_ROWSfloat(opticalResponse.get_height())",
                      "#defineIS_TRACK(atlas.get_width()>2048u)",
                      "circuitMeasured=IS_TRACK&&FILM_ROWS>500.",
                      "floatid=circuitFinish(p,pigment,primary,mat,recipe,team,race)",
                      "if(circuitMeasured)dyeIndex=id",
                      "specific=localFilm(p,pigment,mat,team,id,stack)",
                      "point.y-alpineRailLift(point)",
                      "railPoint=railDatum(p,team)",
                      "if(onBow(railPoint,team))returnbowFilm(railPoint,team,colour)",
                      "bowInk=team==0.?w17ArcSample(railPoint):railPoint;",
                      "faceFilm=bowMark(bowInk,n,team,",
                      "if(race&&seatBed(p,mat))returncarbon;",
                      "if(race&&podLiner(p,n,mat,team))",
                      "coat=letterPrint(p,team,mat,coat,",
                      "!cockpitReturn(p)&&!onBow(railDatum(p,team),team)",
                      "topReflectance=fitted",
                      "circuitMeasured?480.5+dyeIndex:240.5",
                      "settings.w,settings.y,footprint,angular",
                      "wakeShadow(p,r,coneWidth(min(rough,clear),angular),team,IS_TRACK)",
                      "if(trackEdition){"] {
            XCTAssertTrue(compact.contains(token), "Missing shared paint path \(token)")
        }
        for (path, rows) in [("Atelier.coat", 257), ("Track/Atelier.coat", 516)] {
            let url = project.appendingPathComponent("Paddock/Resources/" + path)
            XCTAssertEqual(try Data(contentsOf: url).count, 64 * rows * 5 * 8)
        }
    }

    #if canImport(Metal) && os(macOS)
    private struct Sample {
        let label: String
        let pointAndPart: SIMD4<Float>
        let pigmentAndRecipe: SIMD4<Float>
        let teamAndRace: SIMD2<Float>
        let expected: UInt32

        init(_ name: String, _ part: SIMD4<Float>, _ pigment: SIMD4<Float>, _ team: SIMD2<Float>, _ id: UInt32) {
            label = name
            pointAndPart = part
            pigmentAndRecipe = pigment
            teamAndRace = team
            expected = id
        }
    }

    // Keep positions and pigment samples independent of the shader's classification logic.
    private let cases: [Sample] = [
        Sample("W17 silver", SIMD4(0.24, 0.46, 0.58, 1), SIMD4(0.776, 0.78, 0.784, 2), SIMD2(0, 1), 10),
        Sample("SF-26 paint", SIMD4(0.24, 0.46, 0.58, 2), SIMD4(0.82, 0.069, 0.091, 2), SIMD2(1, 1), 11),
        Sample("MCL40 papaya", SIMD4(0.24, 0.46, 0.58, 3), SIMD4(1, 0.405, 0.01, 1), SIMD2(2, 1), 1),
        Sample("RB22 gloss", SIMD4(0.24, 0.46, 0.58, 2), SIMD4(0.07, 0.18, 0.49, 2), SIMD2(3, 1), 6),
        Sample("AMR26 paint", SIMD4(0.24, 0.46, 0.58, 2), SIMD4(0.012, 0.349, 0.306, 2), SIMD2(4, 1), 12),
        Sample("A526 blue", SIMD4(0.24, 0.46, 0.58, 2), SIMD4(0.047, 0.259, 0.604, 2), SIMD2(5, 1), 14),
        Sample("FW48 blue", SIMD4(0.24, 0.46, 0.58, 2), SIMD4(0.086, 0.271, 0.85, 2), SIMD2(6, 1), 13),
        Sample("VCARB 03 blue", SIMD4(0.24, 0.46, 0.58, 2), SIMD4(0.036, 0.126, 0.548, 3), SIMD2(7, 1), 6),
        Sample("VF-26 red", SIMD4(0.24, 0.46, 0.58, 3), SIMD4(0.827, 0.055, 0.037, 3), SIMD2(8, 1), 0),
        Sample("R26 silver", SIMD4(0.24, 0.46, 0.58, 2), SIMD4(0.705, 0.712, 0.73, 2), SIMD2(9, 1), 10),
        Sample("MAC-26 graphite", SIMD4(0.24, 0.46, 0.58, 2), SIMD4(0.194, 0.196, 0.211, 3), SIMD2(10, 1), 6),
        Sample("W17 turquoise", SIMD4(0.24, 0.46, 0.58, 2), SIMD4(0.02, 0.826, 0.747, 2), SIMD2(0, 1), 16),
        Sample("W17 nose ink", SIMD4(-1.7, 0.534, 0.031, 1), SIMD4(0.056, 0.056, 0.056, 2), SIMD2(0, 1), 9),
        Sample("RB22 painted sun", SIMD4(0.24, 0.46, 0.58, 1), SIMD4(0.946, 0.684, 0.014, 2), SIMD2(3, 1), 0),
        Sample("RB22 red print", SIMD4(0.24, 0.46, 0.58, 3), SIMD4(0.784, 0.095, 0.034, 2), SIMD2(3, 1), 18),
        Sample("RB22 white print", SIMD4(0.24, 0.46, 0.58, 2), SIMD4(0.989, 0.989, 0.989, 2), SIMD2(3, 1), 7),
        Sample("RB22 side return", SIMD4(0.26, 0.157, 0.546, 2), SIMD4(0.052, 0.138, 0.315, 2), SIMD2(3, 1), 17),
        Sample("RB22 exposed fin", SIMD4(0.24, 0.46, 0.58, 9), SIMD4(0.06, 0.088, 0.109, 2), SIMD2(3, 1), 8),
        Sample("RB22 floor", SIMD4(0.24, 0.46, 0.58, 10), SIMD4(0.06, 0.088, 0.109, 2), SIMD2(3, 1), 17),
        Sample("RB22 mirror", SIMD4(0.24, 0.46, 0.58, 18), SIMD4(0.057, 0.086, 0.088, 2), SIMD2(3, 1), 8),
        Sample("R26 red field", SIMD4(0.711, 0.492, 0.711, 2), SIMD4(0.928, 0.012, 0.012, 2), SIMD2(9, 1), 11),
        Sample("R26 wordmark", SIMD4(0.271, 0.488, 0.616, 2), SIMD4(0.08, 0.08, 0.08, 2), SIMD2(9, 1), 9),
        Sample("R26 nose transfer", SIMD4(-2.641, 0.311, 0.11, 1), SIMD4(0.918, 0.06, 0.08, 2), SIMD2(9, 1), 18),
        Sample("W17 nickel", SIMD4(-2.727, 0.281, 0.031, 1), SIMD4(0.886, 0.9, 0.92, 2), SIMD2(0, 1), 19),
        Sample("W17 silver centre", SIMD4(-2.65, 0.314, 0.047, 1), SIMD4(0.776, 0.78, 0.784, 2), SIMD2(0, 1), 10),
        Sample("W17 green tape", SIMD4(-2.073, 0.451, 0.11, 1), SIMD4(0.008, 0.73, 0.686, 2), SIMD2(0, 1), 16),
        Sample("SF-26 red cap", SIMD4(-2.769, 0.266, 0, 1), SIMD4(0.82, 0.069, 0.091, 2), SIMD2(1, 1), 11),
        Sample("MCL40 orange corner", SIMD4(-2.34, 0.392, 0.103, 1), SIMD4(1, 0.58, 0.043, 1), SIMD2(2, 1), 1),
        Sample("MCL40 black overprint", SIMD4(-2.01, 0.507, 0.042, 1), SIMD4(0.043, 0.045, 0.046, 1), SIMD2(2, 1), 9),
        Sample("RB22 lower lip", SIMD4(-2.762, 0.212, 0.048, 1), SIMD4(0.043, 0.043, 0.074, 2), SIMD2(3, 1), 17),
        Sample("RB22 satin bridge", SIMD4(-0.445, 0.866, 0.117, 11), SIMD4(0.07, 0.084, 0.105, 2), SIMD2(3, 1), 17),
        Sample("AMR26 green arch", SIMD4(-0.356, 0.852, 0.218, 11), SIMD4(0.012, 0.349, 0.306, 2), SIMD2(4, 1), 12),
        Sample("A526 dyed cap", SIMD4(-2.644, 0.302, 0.035, 1), SIMD4(0.047, 0.259, 0.604, 2), SIMD2(5, 1), 14),
        Sample("FW48 edge", SIMD4(-2.57, 0.32, 0.083, 1), SIMD4(0.81, 0.133, 0.168, 2), SIMD2(6, 1), 18),
        Sample("VCARB carbon arc", SIMD4(-2.787, 0.24, 0.04, 1), SIMD4(0.07, 0.08, 0.096, 3), SIMD2(7, 1), 17),
        Sample("VCARB Ford", SIMD4(-2.709, 0.267, 0.022, 1), SIMD4(0.03, 0.184, 0.53, 3), SIMD2(7, 1), 18),
        Sample("VF-26 pearl", SIMD4(-2.68, 0.327, 0.038, 1), SIMD4(0.94, 0.94, 0.93, 3), SIMD2(8, 1), 3),
        Sample("VF-26 red edge", SIMD4(-2.78, 0.273, 0.084, 1), SIMD4(0.745, 0.024, 0.082, 3), SIMD2(8, 1), 18),
        Sample("VF-26 foot", SIMD4(-0.861, 0.623, 0.026, 11), SIMD4(0.065, 0.065, 0.082, 3), SIMD2(8, 1), 8),
        Sample("R26 rings", SIMD4(-2.757, 0.273, 0.039, 1), SIMD4(0.92, 0.063, 0.125, 2), SIMD2(9, 1), 18),
        Sample("R26 aluminium", SIMD4(-2.699, 0.3, 0.062, 1), SIMD4(0.702, 0.719, 0.735, 2), SIMD2(9, 1), 10),
        Sample("MAC-26 overprint", SIMD4(-2.31, 0.443, 0.026, 1), SIMD4(0.033, 0.035, 0.036, 3), SIMD2(10, 1), 9),
        Sample("MAC-26 shoulder", SIMD4(-2.324, 0.443, 0.027, 1), SIMD4(0.954, 0.952, 0.932, 3), SIMD2(10, 1), 3),
        Sample("W17 endplate", SIMD4(-2.283, 0.228, 0.664, 17), SIMD4(0.035, 0.039, 0.067, 2), SIMD2(0, 1), 8),
        Sample("W17 IWC", SIMD4(-2.408, 0.267, -0.663, 17), SIMD4(0.967, 0.969, 0.976, 2), SIMD2(0, 1), 7),
        Sample("SF-26 endplate", SIMD4(-2.421, 0.193, 0.658, 17), SIMD4(0.031, 0.035, 0.067, 2), SIMD2(1, 1), 8),
        Sample("MCL40 orange panel", SIMD4(-2.38, 0.193, 0.667, 17), SIMD4(1, 0.38, 0.008, 1), SIMD2(2, 1), 18),
        Sample("MCL40 shelf recess", SIMD4(-2.208, 0.295, -0.661, 17), SIMD4(0.047, 0.055, 0.078, 1), SIMD2(2, 1), 17),
        Sample("RB22 blue laminate", SIMD4(-2.428, 0.218, -0.659, 17), SIMD4(0.055, 0.098, 0.275, 2), SIMD2(3, 1), 8),
        Sample("AMR26 panel", SIMD4(-2.396, 0.212, 0.66, 17), SIMD4(0, 0.318, 0.263, 2), SIMD2(4, 1), 18),
        Sample("AMR26 sensor surround", SIMD4(-2.168, 0.241, 0.662, 17), SIMD4(0.133, 0.118, 0.133, 2), SIMD2(4, 1), 8),
        Sample("A526 pink panel", SIMD4(-2.4, 0.159, 0.66, 17), SIMD4(0.937, 0.431, 0.694, 2), SIMD2(5, 1), 18),
        Sample("FW48 carbon wall", SIMD4(-2.31, 0.255, 0.663, 17), SIMD4(0.043, 0.043, 0.063, 2), SIMD2(6, 1), 8),
        Sample("VCARB-03 Cash App", SIMD4(-2.409, 0.245, -0.668, 17), SIMD4(0.057, 0.064, 0.078, 3), SIMD2(7, 1), 8),
        Sample("VF-26 endplate", SIMD4(-2.4, 0.226, 0.661, 17), SIMD4(0.937, 0.922, 0.922, 3), SIMD2(8, 1), 7),
        Sample("R26 endplate", SIMD4(-2.363, 0.23, 0.666, 17), SIMD4(0.035, 0.043, 0.071, 2), SIMD2(9, 1), 8),
        Sample("MAC-26 endplate", SIMD4(-2.416, 0.21, 0.665, 17), SIMD4(0.043, 0.051, 0.075, 3), SIMD2(10, 1), 8),
        Sample("MCL40 diveplane", SIMD4(-2.211, 0.289, -0.787, 17), SIMD4(0.05, 0.054, 0.073, 1), SIMD2(2, 1), 17),
        Sample("AMR26 diveplane", SIMD4(-2.39, 0.303, -0.787, 17), SIMD4(0.05, 0.054, 0.073, 2), SIMD2(4, 1), 8),
        Sample("A526 diveplane", SIMD4(-2.37, 0.285, -0.787, 17), SIMD4(0.05, 0.054, 0.073, 2), SIMD2(5, 1), 8),
        Sample("FW48 diveplane", SIMD4(-2.416, 0.298, -0.787, 17), SIMD4(0.05, 0.054, 0.073, 2), SIMD2(6, 1), 8),
        Sample("VF-26 diveplane", SIMD4(-2.36, 0.319, -0.787, 17), SIMD4(0.05, 0.054, 0.073, 3), SIMD2(8, 1), 8),
        Sample("R26 diveplane", SIMD4(-2.39, 0.31, -0.787, 17), SIMD4(0.043, 0.055, 0.078, 2), SIMD2(9, 1), 8),
        Sample("MAC-26 diveplane", SIMD4(-2.36, 0.337, -0.787, 17), SIMD4(0.063, 0.075, 0.102, 3), SIMD2(10, 1), 8),
        Sample("MAC-26 return foil", SIMD4(-2.48, 0.166, -0.664, 17), SIMD4(0.659, 0.651, 0.635, 3), SIMD2(10, 1), 19),
        Sample("W17 main plane", SIMD4(-2.603, 0.123, 0.47, 10), SIMD4(0.029, 0.032, 0.042, 2), SIMD2(0, 1), 17),
        Sample("SF-26 main plane", SIMD4(-2.603, 0.123, 0.47, 10), SIMD4(0.029, 0.032, 0.042, 2), SIMD2(1, 1), 17),
        Sample("MCL40 main plane", SIMD4(-2.603, 0.123, 0.47, 10), SIMD4(0.029, 0.032, 0.042, 1), SIMD2(2, 1), 17),
        Sample("RB22 main plane", SIMD4(-2.603, 0.123, 0.47, 10), SIMD4(0.029, 0.032, 0.042, 2), SIMD2(3, 1), 17),
        Sample("AMR26 main plane", SIMD4(-2.603, 0.123, 0.47, 10), SIMD4(0.029, 0.032, 0.042, 2), SIMD2(4, 1), 17),
        Sample("A526 main plane", SIMD4(-2.603, 0.123, 0.47, 10), SIMD4(0.029, 0.032, 0.042, 2), SIMD2(5, 1), 17),
        Sample("FW48 main plane", SIMD4(-2.603, 0.123, 0.47, 10), SIMD4(0.029, 0.032, 0.042, 2), SIMD2(6, 1), 17),
        Sample("VCARB-03 main plane", SIMD4(-2.603, 0.123, 0.47, 10), SIMD4(0.029, 0.032, 0.042, 3), SIMD2(7, 1), 17),
        Sample("VF-26 main plane", SIMD4(-2.603, 0.123, 0.47, 10), SIMD4(0.029, 0.032, 0.042, 3), SIMD2(8, 1), 17),
        Sample("R26 main plane", SIMD4(-2.603, 0.123, 0.47, 10), SIMD4(0.029, 0.032, 0.042, 2), SIMD2(9, 1), 17),
        Sample("MAC-26 main plane", SIMD4(-2.603, 0.123, 0.47, 10), SIMD4(0.029, 0.032, 0.042, 3), SIMD2(10, 1), 17),
        Sample("W17 front collar", SIMD4(-0.86725, 0.66212, 0.10725, 11), SIMD4(0.078431, 0.086275, 0.101961, 2), SIMD2(0, 1), 8),
        Sample("SF-26 front collar", SIMD4(-0.84312, 0.6675, 0.12675, 11), SIMD4(0.078431, 0.082353, 0.101961, 2), SIMD2(1, 1), 8),
        Sample("MCL40 front collar", SIMD4(-0.843, 0.67538, 0.05875, 11), SIMD4(0.07451, 0.078431, 0.105882, 2), SIMD2(2, 1), 17),
        Sample("RB22 front collar", SIMD4(-0.92925, 0.659, 0.0905, 11), SIMD4(0.062745, 0.101961, 0.207843, 2), SIMD2(3, 1), 17),
        Sample("AMR26 front collar", SIMD4(-0.96088, 0.66588, 0.07275, 11), SIMD4(0, 0.345098, 0.286275, 2), SIMD2(4, 1), 12),
        Sample("A526 front collar", SIMD4(-0.84275, 0.65212, 0.10262, 11), SIMD4(0.92549, 0.533333, 0.72549, 2), SIMD2(5, 1), 0),
        Sample("FW48 front collar", SIMD4(-0.886, 0.66638, 0.11075, 11), SIMD4(0.043137, 0.207843, 0.603922, 2), SIMD2(6, 1), 13),
        Sample("VCARB-03 front collar", SIMD4(-0.89125, 0.68438, 0.08925, 11), SIMD4(0.956863, 0.94902, 0.92549, 3), SIMD2(7, 1), 3),
        Sample("VF-26 front collar", SIMD4(-0.8635, 0.670375, 0.059375, 11), SIMD4(0.098, 0.110, 0.145, 3), SIMD2(8, 1), 8),
        Sample("VF-26 opposite return", SIMD4(-0.862875, 0.668375, -0.093, 11), SIMD4(0.098, 0.110, 0.145, 3), SIMD2(8, 1), 8),
        Sample("VF-26 mirror pedestal", SIMD4(-0.537, 0.641125, -0.533125, 2), SIMD4(0.910, 0.906, 0.894, 3), SIMD2(8, 1), 3),
        Sample("VF-26 arming panel", SIMD4(-1.113, 0.631, 0.067, 1), SIMD4(0.098, 0.11, 0.145, 3), SIMD2(8, 1), 8),
        Sample("MAC-26 number bed", SIMD4(-1.382, 0.599, 0.049, 1), SIMD4(0.094, 0.11, 0.145, 3), SIMD2(10, 1), 17),
        Sample("FW48 nose blue", SIMD4(-2.382, 0.419, 0.061, 1), SIMD4(0.086, 0.271, 0.85, 2), SIMD2(6, 1), 13),
        Sample("AMR26 green spine", SIMD4(-2.012, 0.541, 0.024, 1), SIMD4(0.012, 0.349, 0.306, 2), SIMD2(4, 1), 12),
        Sample("R26 front collar", SIMD4(-0.89575, 0.67875, 0.07162, 11), SIMD4(0.219608, 0.219608, 0.239216, 2), SIMD2(9, 1), 2),
        Sample("MAC-26 front collar", SIMD4(-0.8315, 0.67588, 0.09375, 11), SIMD4(0.109804, 0.12549, 0.164706, 3), SIMD2(10, 1), 8),
        Sample("W17 arch skin", SIMD4(-0.557, 0.822, 0.075, 11), SIMD4(0.07, 0.077, 0.087, 2), SIMD2(0, 1), 6),
        Sample("SF-26 arch skin", SIMD4(-0.574, 0.843, 0.075, 11), SIMD4(0.09, 0.09, 0.1, 2), SIMD2(1, 1), 6),
        Sample("MCL40 arch skin", SIMD4(-0.589, 0.847, 0.075, 11), SIMD4(0.084, 0.084, 0.097, 1), SIMD2(2, 1), 17),
        Sample("RB22 arch skin", SIMD4(-0.651, 0.841, 0.075, 11), SIMD4(0.062, 0.077, 0.122, 2), SIMD2(3, 1), 17),
        Sample("AMR26 arch skin", SIMD4(-0.697, 0.86, 0.075, 11), SIMD4(0, 0.49, 0.416, 2), SIMD2(4, 1), 12),
        Sample("A526 arch skin", SIMD4(-0.605625, 0.84625, 0.081375, 11), SIMD4(0.929, 0.557, 0.729, 2), SIMD2(5, 1), 0),
        // This vertex lies above the former cut but below the lifted bow.
        Sample("A526 pink post", SIMD4(-0.787875, 0.708125, 0.012, 11), SIMD4(0.929, 0.557, 0.729, 2), SIMD2(5, 1), 0),
        Sample("FW48 arch skin", SIMD4(-0.643, 0.842, 0.075, 11), SIMD4(0.069, 0.08, 0.113, 2), SIMD2(6, 1), 6),
        Sample("VCARB-03 arch skin", SIMD4(-0.609, 0.853, 0.075, 11), SIMD4(0.067, 0.08, 0.106, 3), SIMD2(7, 1), 17),
        Sample("VF-26 arch skin", SIMD4(-0.611, 0.833, 0.075, 11), SIMD4(0.914, 0.91, 0.902, 3), SIMD2(8, 1), 3),
        Sample("R26 arch skin", SIMD4(-0.659, 0.854, 0.075, 11), SIMD4(0.537, 0.537, 0.545, 2), SIMD2(9, 1), 10),
        Sample("MAC-26 arch skin", SIMD4(-0.536, 0.856, 0.075, 11), SIMD4(0.878, 0.882, 0.886, 3), SIMD2(10, 1), 3),
        Sample("R26 inlet land", SIMD4(-2.894, 0.226, 0.04, 1), SIMD4(0.636, 0.637, 0.664, 2), SIMD2(9, 1), 10),
        Sample("R26 centre ink", SIMD4(-2.493, 0.381, 0.032, 1), SIMD4(0.055, 0.063, 0.082, 2), SIMD2(9, 1), 9),
        Sample("VF-26 matte type", SIMD4(-2.429, 0.409, 0.034, 1), SIMD4(0.069, 0.065, 0.071, 3), SIMD2(8, 1), 9),
        Sample("MAC-26 tricolour", SIMD4(-1.871, 0.533, 0.04, 1), SIMD4(0.929, 0.915, 0.9, 3), SIMD2(10, 1), 3),
        Sample("RB22 bow white", SIMD4(-0.549, 0.842, 0.193, 11), SIMD4(0.946, 0.947, 0.948, 2), SIMD2(3, 1), 7),
        Sample("W17 bow pinstripe", SIMD4(-0.519, 0.841, 0.051, 11), SIMD4(0.014, 0.731, 0.655, 2), SIMD2(0, 1), 16),
        Sample("MAC-26 carbon lip", SIMD4(-0.513, 0.838, 0.119, 11), SIMD4(0.073, 0.075, 0.083, 3), SIMD2(10, 1), 8),
        Sample("RB22 alternate finish", SIMD4(0.24, 0.46, 0.58, 2), SIMD4(0.07, 0.18, 0.49, 2), SIMD2(3, 0), 2),
        Sample("SF-26 receiver at last grid interval", SIMD4(0.25, 1.071, 0.133875, 29), SIMD4(0.055, 0.059, 0.067, 2), SIMD2(1, 1), 17),
        Sample("SF-26 opposite cap", SIMD4(0.25, 1.071, -0.134, 29), SIMD4(0.913, 0.984, 0.029, 2), SIMD2(1, 1), 18),
        Sample("MCL40 receiver at last grid interval", SIMD4(0.25, 1.088, 0.132875, 29), SIMD4(0.055, 0.059, 0.067, 2), SIMD2(2, 1), 17),
        Sample("MCL40 opposite cap", SIMD4(0.25, 1.088, -0.133, 29), SIMD4(0.913, 0.984, 0.029, 2), SIMD2(2, 1), 18),
        Sample("AMR26 receiver at last grid interval", SIMD4(0.13, 1.098, 0.135875, 29), SIMD4(0.055, 0.059, 0.067, 2), SIMD2(4, 1), 17),
        Sample("AMR26 opposite cap", SIMD4(0.13, 1.098, -0.136, 29), SIMD4(0.913, 0.984, 0.029, 2), SIMD2(4, 1), 18),
        Sample("FW48 receiver at last grid interval", SIMD4(0.18, 1.077, 0.132875, 29), SIMD4(0.055, 0.059, 0.067, 2), SIMD2(6, 1), 17),
        Sample("FW48 opposite cap", SIMD4(0.18, 1.077, -0.133, 29), SIMD4(0.913, 0.984, 0.029, 2), SIMD2(6, 1), 18),
        Sample("A526 port optical case", SIMD4(0.21, 1.08, -0.13, 29), SIMD4(0.055, 0.059, 0.067, 2), SIMD2(5, 1), 17),
        Sample("A526 stbd optical case", SIMD4(0.27, 1.08, 0.11, 29), SIMD4(0.055, 0.059, 0.067, 2), SIMD2(5, 0), 17),
        Sample("A526 camera end print", SIMD4(0.22, 1.07, 0.135, 29), SIMD4(0.913, 0.984, 0.029, 2), SIMD2(5, 1), 18),
        Sample("A526 central camera stripe", SIMD4(0.25, 1.09, 0.08, 29), SIMD4(0.913, 0.984, 0.029, 2), SIMD2(5, 1), 18),
        Sample("A526 nose camera", SIMD4(-0.99, 0.647, 0.11, 30), SIMD4(0.25, 0.26, 0.3, 2), SIMD2(5, 1), 18)
    ]

    // The calibrated film ID and the local artist parameters are separate.
    // Store the expected coverage, roughness and metallic fraction explicitly
    // so a change in either renderer is visible to both independent tests.
    private let localExpected: [String: SIMD3<Float>] = [
        "W17 arch skin": SIMD3(0.251, 0.238, 0.128),
        "SF-26 arch skin": SIMD3(0.176, 0.311, 0.115),
        "MCL40 arch skin": SIMD3(0.143, 0.359, 0.084),
        "RB22 arch skin": SIMD3(0.074, 0.42, 0.027),
        "AMR26 arch skin": SIMD3(0.265, 0.221, 0.527),
        "A526 arch skin": SIMD3(0.149, 0.331, 0.045),
        "A526 pink post": SIMD3(0.584, 0.31065, 0.1659),
        "FW48 arch skin": SIMD3(0.218, 0.308, 0.082),
        "VCARB-03 arch skin": SIMD3(0.122, 0.387, 0.049),
        "VF-26 arch skin": SIMD3(0.133, 0.336, 0.055),
        "R26 arch skin": SIMD3(0.243, 0.254, 0.786),
        "MAC-26 arch skin": SIMD3(0.142, 0.327, 0.072),
        "R26 inlet land": SIMD3(0.137, 0.357, 0.583),
        "R26 centre ink": SIMD3(0.056, 0.429, 0.02),
        "VF-26 matte type": SIMD3(0.026, 0.534, 0.006),
        "MAC-26 tricolour": SIMD3(0.067, 0.432, 0.026),
        "RB22 bow white": SIMD3(0.087, 0.379, 0.022),
        "W17 bow pinstripe": SIMD3(0.16, 0.25, 0.11),
        "MAC-26 carbon lip": SIMD3(0.102, 0.342, 0.052),
        "W17 front collar": SIMD3(0.199, 0.281, 0.19),
        "SF-26 front collar": SIMD3(0.168, 0.317, 0.1),
        "MCL40 front collar": SIMD3(0.121, 0.361, 0.07),
        "RB22 front collar": SIMD3(0.126, 0.344, 0.08),
        "AMR26 front collar": SIMD3(0.275, 0.239, 0.48),
        "A526 front collar": SIMD3(0.205, 0.302, 0.163),
        "FW48 front collar": SIMD3(0.198, 0.264, 0.41),
        "VCARB-03 front collar": SIMD3(0.17, 0.306, 0.12),
        "VF-26 front collar": SIMD3(0.051, 0.471, 0.052),
        "R26 front collar": SIMD3(0.212, 0.279, 0.52),
        "MAC-26 front collar": SIMD3(0.193, 0.285, 0.245),
        "W17 nickel": SIMD3(0.156, 0.207, 0.68),
        "W17 silver centre": SIMD3(0.370, 0.194, 0.794),
        "W17 green tape": SIMD3(0.162, 0.271, 0.291),
        "SF-26 red cap": SIMD3(0.222, 0.257, 0.21),
        "MCL40 orange corner": SIMD3(0.076, 0.342, 0.047),
        "MCL40 black overprint": SIMD3(0.065, 0.383, 0.015),
        "RB22 lower lip": SIMD3(0.081, 0.379, 0.045),
        "RB22 satin bridge": SIMD3(0.074, 0.420, 0.027),
        "AMR26 green arch": SIMD3(0.241, 0.25, 0.67),
        "A526 dyed cap": SIMD3(0.265, 0.298, 0.601),
        "FW48 edge": SIMD3(0.113, 0.328, 0.059),
        "VCARB carbon arc": SIMD3(0.227, 0.31, 0.098),
        "VCARB Ford": SIMD3(0.046, 0.376, 0.021),
        "VF-26 pearl": SIMD3(0.144, 0.284, 0.174),
        "VF-26 red edge": SIMD3(0.074, 0.391, 0.048),
        "VF-26 foot": SIMD3(0.11, 0.34, 0.098),
        "R26 rings": SIMD3(0.099, 0.338, 0.035),
        "R26 aluminium": SIMD3(0.362, 0.187, 0.775),
        "VF-26 opposite return": SIMD3(0.051, 0.471, 0.052),
        "VF-26 mirror pedestal": SIMD3(0.118, 0.361, 0.057),
        "VF-26 arming panel": SIMD3(0.048, 0.491, 0.042),
        "MAC-26 number bed": SIMD3(0.117, 0.367, 0.305),
        "FW48 nose blue": SIMD3(0.238, 0.309, 0.582),
        "AMR26 green spine": SIMD3(0.232, 0.255, 0.65),
        "MAC-26 overprint": SIMD3(0.062, 0.382, 0.013),
        "MAC-26 shoulder": SIMD3(0.267, 0.264, 0.207),
        "W17 endplate": SIMD3(0.056, 0.311, 0.042),
        "W17 IWC": SIMD3(0.082, 0.374, 0.027),
        "SF-26 endplate": SIMD3(0.052, 0.335, 0.038),
        "MCL40 orange panel": SIMD3(0.078, 0.347, 0.061),
        "MCL40 shelf recess": SIMD3(0.075, 0.322, 0.047),
        "RB22 blue laminate": SIMD3(0.146, 0.298, 0.051),
        "AMR26 panel": SIMD3(0.242, 0.246, 0.632),
        "AMR26 sensor surround": SIMD3(0.075, 0.322, 0.047),
        "A526 pink panel": SIMD3(0.19, 0.283, 0.224),
        "FW48 carbon wall": SIMD3(0.092, 0.246, 0.049),
        "VCARB-03 Cash App": SIMD3(0.082, 0.374, 0.027),
        "VF-26 endplate": SIMD3(0.158, 0.289, 0.074),
        "R26 endplate": SIMD3(0.046, 0.337, 0.025),
        "MAC-26 endplate": SIMD3(0.117, 0.258, 0.071),
        "MCL40 diveplane": SIMD3(0.125, 0.254, 0.095),
        "AMR26 diveplane": SIMD3(0.236, 0.251, 0.082),
        "A526 diveplane": SIMD3(0.125, 0.289, 0.093),
        "FW48 diveplane": SIMD3(0.233, 0.212, 0.097),
        "VF-26 diveplane": SIMD3(0.208, 0.229, 0.091),
        "R26 diveplane": SIMD3(0.018, 0.404, 0.041),
        "MAC-26 diveplane": SIMD3(0.041, 0.346, 0.054),
        "MAC-26 return foil": SIMD3(0.154, 0.281, 0.292),
        "W17 main plane": SIMD3(0.124, 0.322, 0.127),
        "SF-26 main plane": SIMD3(0.093, 0.327, 0.127),
        "MCL40 main plane": SIMD3(0.081, 0.378, 0.127),
        "RB22 main plane": SIMD3(0.047, 0.428, 0.127),
        "AMR26 main plane": SIMD3(0.156, 0.294, 0.127),
        "A526 main plane": SIMD3(0.069, 0.369, 0.127),
        "FW48 main plane": SIMD3(0.124, 0.328, 0.127),
        "VCARB-03 main plane": SIMD3(0.062, 0.377, 0.127),
        "VF-26 main plane": SIMD3(0.072, 0.351, 0.127),
        "R26 main plane": SIMD3(0.113, 0.328, 0.127),
        "MAC-26 main plane": SIMD3(0.114, 0.329, 0.127),
    ]

    func testTrackMaterialRoutingOnAvailableMetalDevice() throws {
        guard let device = MTLCreateSystemDefaultDevice() else {
            throw XCTSkip("Host has no Metal device. Source and resource checks still run.")
        }
        let program = try shader() + """

        // Sample the actual shoulder evaluator away from the decal rectangle.
        // No textures are read on this path, only the two ink screens.
        float shoulderBlue(float x, float z, float3 coat, float up, texture2d<float> atlas, texture3d<float> table) {
            float3 n = float3(0.f, up, 1.f - up);
            return rbShoulder(float3(x, .597f, z), n, coat, .0004f, atlas, atlas, table, atlas,
                              table, table, table, float4(0.f), atlas).b;
        }
        kernel void atelierProbe(device const float4 *inputs [[buffer(0)]],
                                 device uint4 *result [[buffer(1)]],
                                 texture2d<float> atlas [[texture(0)]],
                                 texture3d<float> opticalResponse [[texture(1)]],
                                 uint i [[thread_position_in_grid]]) {
            float4 p = inputs[3*i], ink = inputs[3*i+1], team = inputs[3*i+2];
            float id = circuitFinish(p.xyz, ink.xyz, float3(.776f,.78f,.784f), p.w, ink.w, team.x, team.y);
            float row = (480.5f + id) / FILM_ROWS;
            float coating = FILM_TABLE(float3(32.5f/64.f,row,.5f)).x;
            float3 nominal = circuitStack(id);
            float3 fitted = team.y > .5f ? localFilm(p.xyz, ink.xyz, p.w, team.x, id, nominal) : nominal;
            // The two sides share one developed print. Probe the small star
            // closest to the shoulder lettering and the vacated location.
            float4 foil = float4(coverFoil(float3(1.386f,.64625f,.100f)),
                                 coverFoil(float3(1.386f,.64625f,-.100f)),
                                 coverFoil(float3(1.385f,.6125f,.100f)),
                                 coverFoil(float3(1.462f,.66625f,.100f)));
            float3 scarlet = float3(.753f,.03f,.052f);
            float4 vf = float4(vfPedestal(float3(-.537f,.641125f,-.533125f)),
                               vfPedestal(float3(-.57f,.680f,.53f)),
                               vfReturn(float3(-.837f,.65f,-.222f),1.f,scarlet).g,
                               vfReturn(float3(-.837f,.60f,-.222f),1.f,scarlet).g);
            float4 proof = i == 0 ? foil : vf;
            float3 navy = float3(.05f,.1f,.36f);
            if (i == 2) {
                proof = float4(shoulderBlue(.23f,.465f,navy,1.f,atlas,opticalResponse),
                               shoulderBlue(.23f,-.465f,navy,1.f,atlas,opticalResponse),
                               shoulderBlue(.11f,.465f,navy,1.f,atlas,opticalResponse),
                               shoulderBlue(.01f,.465f,navy,1.f,atlas,opticalResponse));
            } else if (i == 3) {
                proof = float4(shoulderBlue(.23f,.465f,float3(.94f),1.f,atlas,opticalResponse),
                               shoulderBlue(.23f,.465f,float3(.05f),1.f,atlas,opticalResponse),
                               shoulderBlue(.23f,.465f,navy,0.f,atlas,opticalResponse),
                               shoulderBlue(.23f,.21f,navy,1.f,atlas,opticalResponse));
            } else if (i == 4) {
                // Same centre on both sides, then the old die at half-height.
                proof = float4(rbSideFilm(float3(.175f,.388f,-.52f)),
                               rbSideFilm(float3(.175f,.388f, .52f)));
            } else if (i == 5) {
                float2 edge = float2(.175f,.388f) + .066f * float2(.219846204f,.975534544f);
                proof = float4(rbSideFilm(float3(edge,-.52f)), rbSideFilm(float3(.175f,.388f,.21f)));
            } else if (i == 6) {
                // W17 at 255 mm along the arch. The decal centre in the
                // atlas is at 193 mm. Both readers must keep their side.
                float3 left = w17ArcSample(float3(-.42932115f,.81849207f,-.22253176f));
                float3 right = w17ArcSample(float3(-.42932115f,.81849207f,.22253176f));
                proof = float4(left, right.z);
            } else if (i == 7) {
                float3 nose = float3(-.519f,.841f,.051f);
                float3 foot = float3(-.79f,.681f,.114f);
                float3 rim = float3(-.322f,.615f,.185f);
                float3 inward = float3(0.f,0.f,-1.f);
                proof = float4(distance(w17ArcSample(nose),nose), distance(w17ArcSample(foot),foot),
                               podLiner(rim,inward,2.f,2.f) ? 1.f : 0.f,
                               podLiner(rim,inward,2.f,0.f) ? 1.f : 0.f);
            } else if (i == 8) {
                float3 bed = float3(-.317f,.378f,.143f);
                float3 shell = float3(-.317f,.378f,.264f);
                proof = float4(seatBed(bed,1.f) ? 1.f : 0.f, seatBed(bed,2.f) ? 1.f : 0.f,
                               seatBed(shell,1.f) ? 1.f : 0.f, seatBed(bed,11.f) ? 1.f : 0.f);
            }
            result[3*i+2] = as_type<uint4>(proof);
            result[3*i+1] = uint4(as_type<uint>(fitted.x), as_type<uint>(fitted.y), as_type<uint>(fitted.z), 1u);
            result[3*i] = uint4(uint(id), uint(FILM_ROWS), uint(IS_TRACK), uint(as_type<ushort>(half(coating))));
        }
        """
        let library = try device.makeLibrary(source: program, options: nil)
        for (row, edition) in [(0, true), (9, true), (10, true), (0, false)] {
            let constants = MTLFunctionConstantValues()
            var model = Float(row), track = edition
            constants.setConstantValue(&model, type: .float, index: 0)
            constants.setConstantValue(&track, type: .bool, index: 1)
            let fn = try library.makeFunction(name: "paddockCarFragment", constantValues: constants)
            XCTAssertEqual(fn.functionType, .fragment)
        }
        let fn = try XCTUnwrap(library.makeFunction(name: "atelierProbe"))
        let pipeline = try device.makeComputePipelineState(function: fn)
        let atlas = try XCTUnwrap(device.makeTexture(descriptor: .texture2DDescriptor(
            pixelFormat: .r8Unorm, width: 4096, height: 1, mipmapped: false)))
        let desc = MTLTextureDescriptor()
        desc.textureType = .type3D
        desc.pixelFormat = .rgba16Float
        desc.width = 64
        desc.height = 516
        desc.depth = 5
        desc.storageMode = device.hasUnifiedMemory ? .shared : .managed
        desc.usage = .shaderRead
        let volume = try XCTUnwrap(device.makeTexture(descriptor: desc))
        let raw = try Data(contentsOf: project.appendingPathComponent("Paddock/Resources/Track/Atelier.coat"))
        guard raw.count == 64 * 516 * 5 * 8 else { return XCTFail("Invalid optical volume") }
        raw.withUnsafeBytes { (bytes: UnsafeRawBufferPointer) in
            volume.replace(region: MTLRegionMake3D(0, 0, 0, 64, 516, 5), mipmapLevel: 0, slice: 0,
                           withBytes: bytes.baseAddress!, bytesPerRow: 64 * 8, bytesPerImage: 516 * 64 * 8)
        }
        let samples = cases.flatMap { item in
            [item.pointAndPart, item.pigmentAndRecipe, SIMD4<Float>(item.teamAndRace.x, item.teamAndRace.y, 0, 0)]
        }
        let output = try XCTUnwrap(device.makeBuffer(length: MemoryLayout<SIMD4<UInt32>>.stride * 3 * cases.count,
                                                     options: .storageModeShared))
        let queue = try XCTUnwrap(device.makeCommandQueue())
        let command = try XCTUnwrap(queue.makeCommandBuffer())
        let encoder = try XCTUnwrap(command.makeComputeCommandEncoder())
        encoder.setComputePipelineState(pipeline)
        // The complete set of material probes now spans several kilobytes.
        let input = try samples.withUnsafeBytes { bytes in
            try XCTUnwrap(device.makeBuffer(bytes: bytes.baseAddress!, length: bytes.count,
                                            options: .storageModeShared))
        }
        encoder.setBuffer(input, offset: 0, index: 0)
        encoder.setBuffer(output, offset: 0, index: 1)
        encoder.setTexture(atlas, index: 0)
        encoder.setTexture(volume, index: 1)
        encoder.dispatchThreadgroups(MTLSize(width: cases.count, height: 1, depth: 1),
                                     threadsPerThreadgroup: MTLSize(width: 1, height: 1, depth: 1))
        encoder.endEncoding()
        command.commit()
        command.waitUntilCompleted()
        if let error = command.error { throw error }
        XCTAssertEqual(command.status, .completed)
        let results = output.contents().bindMemory(to: SIMD4<UInt32>.self, capacity: 3 * cases.count)
        let samplesOnCover = results[2]
        for i in [0, 1, 3] {
            XCTAssertEqual(Float(bitPattern: samplesOnCover[i]), 0.525, accuracy: 0.001, "W17 foil \(i)")
        }
        XCTAssertEqual(Float(bitPattern: samplesOnCover.z), 0, accuracy: 0.0001, "Clearance above lettering")
        let pedestal = results[5]
        XCTAssertEqual(Float(bitPattern: pedestal.x), 1, accuracy: 0.0001, "White pedestal")
        XCTAssertEqual(Float(bitPattern: pedestal.y), 0, accuracy: 0.0001, "Carbon underplane")
        XCTAssertEqual(Float(bitPattern: pedestal.z), 0.905882, accuracy: 0.0001, "White crown")
        XCTAssertEqual(Float(bitPattern: pedestal.w), 0.03, accuracy: 0.0001, "Red stripe below crown")
        let indigo: [Float] = [67 / 255, 67 / 255, (116 - 49 * 0.764) / 255, 116 / 255]
        let protected: [Float] = [0.94, 0.05, 0.36, 0.36]
        let centre: [Float] = [0.167, 0.385, 0.167, 0.385]
        let boundary: [Float] = [0.182409, 0.451744, 0.175, 0.388]
        let arch: [Float] = [-0.47298043, 0.82608540, -0.17868159, 0.17868159]
        let limits: [Float] = [0, 0, 1, 0]
        let bed: [Float] = [1, 0, 0, 0]
        for i in 0..<4 {
            XCTAssertEqual(Float(bitPattern: results[20][i]), arch[i], accuracy: 0.00010, "W17 arch \(i)")
            XCTAssertEqual(Float(bitPattern: results[23][i]), limits[i], "Bow, foot and cockpit rim \(i)")
            XCTAssertEqual(Float(bitPattern: results[26][i]), bed[i], "Seat boundary \(i)")
            XCTAssertEqual(Float(bitPattern: results[14][i]), centre[i], accuracy: 0.00001, "RB22 side centre \(i)")
            XCTAssertEqual(Float(bitPattern: results[17][i]), boundary[i], accuracy: 0.00001, "RB22 edge or inlet \(i)")
            XCTAssertEqual(Float(bitPattern: results[8][i]), indigo[i], accuracy: 0.00025, "RB22 screen \(i)")
            XCTAssertEqual(Float(bitPattern: results[11][i]), protected[i], accuracy: 0.00025, "RB22 substrate \(i)")
        }
        for (index, item) in cases.enumerated() {
            let value = results[3 * index]
            if let parameters = localExpected[item.label] {
                let fit = results[3 * index + 1]
                XCTAssertEqual(fit.w, 1, item.label)
                for i in 0..<3 {
                    XCTAssertEqual(Float(bitPattern: fit[i]), parameters[i], accuracy: 0.00025, item.label)
                }
            }
            XCTAssertEqual(value.x, item.expected, item.label)
            XCTAssertEqual(value.y, 516, item.label)
            XCTAssertEqual(value.z, 1, item.label)
            let offset = ((2 * 516 + 480 + Int(item.expected)) * 64 + 32) * 8
            let expected = Int(raw[offset]) + 256 * Int(raw[offset + 1])
            XCTAssertLessThanOrEqual(abs(Int(value.w) - expected), 2, item.label)
        }
    }
    #endif
}
