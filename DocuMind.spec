# -*- mode: python ; coding: utf-8 -*-
import os
from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules, copy_metadata

# Διαφορετικοί φάκελοι διανομής για τις δύο εκδόσεις.
semantic = os.environ.get('DOCUMIND_BUILD_SEMANTIC') == '1'
profile = 'DocuMind-Semantic' if semantic else 'DocuMind'
datas = [('documind/assets', 'documind/assets')] + collect_data_files('customtkinter')
binaries = []
hiddenimports = collect_submodules('uvicorn') + ['documind.gui', 'documind.api', 'pypdf', 'docx']
excludes = ['fitz', 'pymupdf', 'pytesseract']
collection_mode = {}
if semantic:
    # Τα επίσημα hooks αναλαμβάνουν τις βιβλιοθήκες DLL του PyTorch.
    # Συμπεριλαμβάνονται οι δυναμικές εισαγωγές του επιλεγμένου μοντέλου XLM-R.
    st_data, st_bins, st_imports = collect_all('sentence_transformers')
    datas += st_data + copy_metadata('sentence-transformers', recursive=True)
    # Συμπερίληψη των αρχείων δεδομένων του kernels (π.χ. python_depends.json).
    # Η εξάρτηση χρησιμοποιείται από νεότερες εκδόσεις του Transformers.
    datas += collect_data_files('kernels')
    datas += copy_metadata('transformers', recursive=True) + copy_metadata('torch', recursive=True)
    binaries += st_bins
    hiddenimports += st_imports + ['torch', 'transformers', 'tokenizers', 'safetensors.torch']
    for module in ('transformers.models.auto', 'transformers.models.xlm_roberta',
                   'transformers.models.roberta', 'transformers.models.bert'):
        hiddenimports += collect_submodules(module)
    # Διατήρηση πηγαίων αρχείων για lazy imports και introspection.
    collection_mode = {'sentence_transformers': 'pyz+py', 'transformers': 'pyz+py'}
else:
    excludes += ['torch', 'sentence_transformers', 'transformers']

a = Analysis(['launcher.py'], pathex=[], binaries=binaries, datas=datas,
    hiddenimports=hiddenimports, hookspath=[], hooksconfig={}, runtime_hooks=[],
    excludes=excludes, module_collection_mode=collection_mode, noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='DocuMind', debug=False,
          bootloader_ignore_signals=False, strip=False, upx=False, console=True)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name=profile)
