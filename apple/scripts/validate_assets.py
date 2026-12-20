import json
import os
import plistlib
import struct
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def read_png_info(path: str):
    with open(path, "rb") as f:
        header = f.read(26)
    if len(header) < 26 or header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
        raise ValueError(f"Not a valid PNG: {path}")
    width, height, bit_depth, color_type = struct.unpack(">IIBB", header[16:26])
    return width, height, bit_depth, color_type


def validate_appicon(platform_name: str, xcassets_dir: str, require_opaque: bool):
    root_contents = os.path.join(xcassets_dir, "Contents.json")
    assert os.path.isfile(root_contents), f"Missing {root_contents}"
    json.load(open(root_contents, encoding="utf-8"))

    iconset_dir = os.path.join(xcassets_dir, "AppIcon.appiconset")
    contents_path = os.path.join(iconset_dir, "Contents.json")
    assert os.path.isfile(contents_path), f"Missing {contents_path}"
    data = json.load(open(contents_path, encoding="utf-8"))
    images = data.get("images", [])
    assert images, f"Empty images list in {contents_path}"

    has_1024 = False
    for entry in images:
        fn = entry["filename"]
        size_pt = int(entry["size"].split("x")[0])
        scale = int(entry["scale"].replace("x", ""))
        expected_px = size_pt * scale
        png_path = os.path.join(iconset_dir, fn)
        assert os.path.isfile(png_path), f"Missing icon PNG: {png_path}"
        w, h, _, color_type = read_png_info(png_path)
        assert (w, h) == (expected_px, expected_px), f"{fn}: got {w}x{h}, expected {expected_px}x{expected_px}"
        if require_opaque:
            # PNG color_type 2 = RGB (no alpha), 0 = grayscale (no alpha); 4/6 have alpha
            assert color_type in (0, 2), f"{platform_name} icon {fn} has alpha channel (color_type={color_type})"
        if (w, h) == (1024, 1024):
            has_1024 = True
    assert has_1024, f"{platform_name} AppIcon.appiconset missing 1024x1024 icon"
    print(f"PASS {platform_name}: {len(images)} icons validated (opaque_required={require_opaque}, 1024x1024 present)")


def validate_configs():
    for rel in (
        "macOS/Info.plist",
        "macOS/AdeetMac.entitlements",
        "macOS/AdeetMacDeveloperID.entitlements",
        "iOS/Info.plist",
        "iOS/AdeetiOS.entitlements",
        "release/ExportOptions-macOS-DeveloperID.plist",
        "release/ExportOptions-macOS-AppStore.plist",
        "release/ExportOptions-iOS-AppStore.plist",
    ):
        p = os.path.join(ROOT, rel)
        with open(p, "rb") as fp:
            plistlib.load(fp)
    print("PASS: All 8 plist and entitlement XML files parsed cleanly.")


if __name__ == "__main__":
    validate_appicon("macOS", os.path.join(ROOT, "macOS", "Assets.xcassets"), require_opaque=False)
    validate_appicon("iOS", os.path.join(ROOT, "iOS", "Assets.xcassets"), require_opaque=True)
    validate_configs()
