# PyInstaller spec for DataGraph. Run through build_app.bat / build_app.sh, which build inside
# .venv-build so that only the packages in build-requirements.txt can end up in the app.
# Output: dist/DataGraph/ (folder with the DataGraph executable); on macOS also dist/DataGraph.app.
import sys

APP = "DataGraph"

a = Analysis(
    ["dgapp/__main__.py"],
    pathex=["."],
    datas=[("examples/demo.dgp", "examples"),     # Help -> Open example
           ("dgapp/assets/icon_*.png", "dgapp/assets")],  # window / Dock icon
    # Imported lazily, so PyInstaller cannot see them: 3D axes, pandas' Excel readers, and
    # the writers matplotlib's savefig picks by file type (Export as PDF / SVG / EPS).
    hiddenimports=["mpl_toolkits.mplot3d", "openpyxl", "xlrd",
                   "matplotlib.backends.backend_pdf", "matplotlib.backends.backend_svg",
                   "matplotlib.backends.backend_ps"],
    # Part of the standard library (so present even in a clean venv) but unused:
    # matplotlib's Tk backend would otherwise bring in Tcl/Tk.
    excludes=["tkinter", "_tkinter"],
    noarchive=False,
)

# Qt files that PySide6's plugins drag in but the app never loads: Qt Quick/QML (via the
# virtual keyboard input plugin), the PDF image plugin, and the software OpenGL fallback
# (matplotlib draws with Agg, not OpenGL).
unused_qt = ("qt6qml", "qt6quick", "qt6virtualkeyboard", "qtvirtualkeyboardplugin",
             "qt6pdf", "qpdf.dll", "opengl32sw")
a.binaries = [b for b in a.binaries
              if not any(k in b[0].lower().replace("\\", "/").rsplit("/", 1)[-1] for k in unused_qt)]

pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=APP,
    console=False,  # GUI app: no terminal window
    icon="dgapp/assets/DataGraph.ico",  # drawn by tools/make_icon.py
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name=APP, upx=False)

if sys.platform == "darwin":
    # Declares the .dgp type and DataGraph as its owner, so Finder shows .dgp files as
    # DataGraph documents and opens them in it on double-click. macOS registers this when the
    # app is first launched or copied to /Applications.
    DGP_UTI = "local.datagraph.dgp"
    app = BUNDLE(
        coll,
        name=f"{APP}.app",
        icon="dgapp/assets/DataGraph.icns",
        bundle_identifier="local.datagraph.DataGraph",
        info_plist={
            "CFBundleName": APP,
            "CFBundleDisplayName": APP,
            "NSHighResolutionCapable": True,
            # The type itself: files ending in .dgp. It conforms to public.data only, not
            # public.zip-archive, so Archive Utility does not claim the files.
            "UTExportedTypeDeclarations": [{
                "UTTypeIdentifier": DGP_UTI,
                "UTTypeDescription": "DataGraph project",
                "UTTypeConformsTo": ["public.data"],
                "UTTypeTagSpecification": {"public.filename-extension": ["dgp"]},
            }],
            # DataGraph opens and saves that type and is its default app.
            "CFBundleDocumentTypes": [{
                "CFBundleTypeName": "DataGraph project",
                "CFBundleTypeRole": "Editor",
                "CFBundleTypeIconFile": "DataGraph.icns",  # .dgp files show the app icon
                "LSHandlerRank": "Owner",
                "LSItemContentTypes": [DGP_UTI],
                "CFBundleTypeExtensions": ["dgp"],  # for older macOS
            }],
        },
    )
