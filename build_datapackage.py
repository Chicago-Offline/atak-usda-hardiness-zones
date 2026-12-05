#!/usr/bin/env python3
"""Build an ATAK Mission Data Package (.zip) wrapping the hardiness zone KMZ.

Deterministic: fixed UID, fixed zip entry timestamps, fixed order -> byte-reproducible.

    python3 build_datapackage.py
"""
import hashlib
import os
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
KMZ = "usda-hardiness-zones-2023.kmz"
OUT = "usda-hardiness-zones-2023-datapackage.zip"

# Stable package UID. Must not change between builds or ATAK treats a rebuild as a
# different package instead of an update.
UID = "a7f3c1d2-5e84-4b19-9c06-2f8d41b7e530"

# Bump per release.  Goes into the manifest name, which is what ATAK shows in the
# Data Packages list, so an operator can tell which build a device has.  The UID
# and zip filename stay fixed so ATAK still treats it as an update, not a copy.
VERSION = "1.0.2"
NAME = "USDA Hardiness Zones 2023 v%s" % VERSION

# ATAK only hands a content entry to import resolvers whose declared content type
# string-equals this parameter.  ImportKMZResolver declares "KML" (its MIME is the
# kmz one); "KMZ" matches nothing, so the file is extracted and then ignored.
CONTENT_TYPE = "KML"

# Pinned so the archive is byte-reproducible (zipfile has no mtime=0 option).
ZIP_DATE = (2026, 11, 29, 0, 0, 0)

MANIFEST = """<?xml version="1.0" encoding="UTF-8"?>
<MissionPackageManifest version="2">
  <Configuration>
    <Parameter name="uid" value="{uid}"/>
    <Parameter name="name" value="{name}"/>
    <Parameter name="onReceiveDelete" value="false"/>
    <Parameter name="remarks" value="USDA Plant Hardiness Zone Map, 2023 revision. 19 toggleable half-zone overlays, contiguous US. Reference only - not a sub-kilometre product. chicagooffline.com"/>
  </Configuration>
  <Contents>
    <Content ignore="false" zipEntry="{kmz}">
      <Parameter name="contentType" value="{content_type}"/>
      <Parameter name="name" value="{name}"/>
      <Parameter name="mimeType" value="application/vnd.google-earth.kmz"/>
      <Parameter name="type" value="file"/>
    </Content>
  </Contents>
</MissionPackageManifest>
"""


def add(zf, arcname, data):
    info = zipfile.ZipInfo(arcname, date_time=ZIP_DATE)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o644 << 16
    zf.writestr(info, data)


def main():
    kmz_path = os.path.join(HERE, KMZ)
    if not os.path.exists(kmz_path):
        raise SystemExit("missing %s - run build_hardiness_kml.py first" % KMZ)

    with open(kmz_path, "rb") as fh:
        kmz_bytes = fh.read()

    manifest = MANIFEST.format(uid=UID, name=NAME, kmz=KMZ, content_type=CONTENT_TYPE)
    out_path = os.path.join(HERE, OUT)

    # The KMZ is already deflated; storing it again just burns CPU for ~0 gain.
    with zipfile.ZipFile(out_path, "w") as zf:
        add(zf, "MANIFEST/manifest.xml", manifest.encode("utf-8"))
        info = zipfile.ZipInfo(KMZ, date_time=ZIP_DATE)
        info.compress_type = zipfile.ZIP_STORED
        info.external_attr = 0o644 << 16
        zf.writestr(info, kmz_bytes)

    with open(out_path, "rb") as fh:
        out_bytes = fh.read()

    print("wrote      %s" % OUT)
    print("size       %d B" % len(out_bytes))
    print("sha256     %s" % hashlib.sha256(out_bytes).hexdigest())
    print("kmz sha256 %s" % hashlib.sha256(kmz_bytes).hexdigest())
    print("uid        %s" % UID)
    with zipfile.ZipFile(out_path) as zf:
        bad = zf.testzip()
        print("testzip    %s" % ("OK" if bad is None else "CORRUPT: %s" % bad))
        for i in zf.infolist():
            print("  entry    %-40s %9d B" % (i.filename, i.file_size))


if __name__ == "__main__":
    main()
