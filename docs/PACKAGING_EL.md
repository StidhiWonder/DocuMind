# DocuMind 1.1.0 — Διανομή Windows

## Προϋποθέσεις

Windows x64, λειτουργικό virtual environment, οι επιλογές `.[api,gui,dev,semantic]`, CPU PyTorch και το ήδη δοκιμασμένο μοντέλο `models/multilingual-minilm`. Απαιτείται επαρκής ελεύθερος χώρος για τα αρχεία κατασκευής, τη διανομή και το προσωρινό αντίγραφό της. Δεν απαιτείται Ollama, Docker ή Tesseract. Το μοντέλο παραμένει εξωτερικό και δεν συμπεριλαμβάνεται στο εκτελέσιμο. Η διανομή δεν είναι ψηφιακά υπογεγραμμένη.

## Κατασκευή

Από CMD στον κατάλογο του project:

```cmd
.\.venv\Scripts\python.exe -m pip install --upgrade "pyinstaller>=6,<7" pyinstaller-hooks-contrib
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1 -Semantic
```

Εναλλακτικό μοντέλο: `-ModelPath "C:\Models\multilingual-minilm"`. Το αυτοματοποιημένο acceptance gate αφορά το δοκιμασμένο MiniLM και μπορεί να απορρίψει άλλο μοντέλο με διαφορετική κατάταξη. Η βασική έκδοση δημιουργείται χωρίς `-Semantic` και δεν περιλαμβάνει PyTorch. Τα αποτελέσματα είναι `dist\DocuMind-Semantic\DocuMind.exe` και `dist\DocuMind\DocuMind.exe` αντίστοιχα. Κρατήστε ολόκληρο τον φάκελο μαζί με `_internal`. Η έκδοση Semantic μπορεί να χρησιμοποιήσει και lexical αναζήτηση χωρίς μοντέλο.

## Απομονωμένος έλεγχος

Το script αντιγράφει τη διανομή σε προσωρινό κατάλογο, χρησιμοποιεί ξεχωριστό `DOCUMIND_HOME`, ενεργοποιεί offline mode, ελέγχει έκδοση, demo, 12 ερωτήσεις αξιολόγησης και cross-language αναζήτηση. Σε αποτυχία διατηρεί τα προσωρινά αρχεία για διάγνωση. Δεν προσπελαύνει τη βιβλιοθήκη του χρήστη.

## Χρήση της διανομής

```cmd
set "HF_HUB_OFFLINE=1"
set "TRANSFORMERS_OFFLINE=1"
set "HF_HUB_DISABLE_TELEMETRY=1"
DocuMind.exe --semantic-path "D:\Models\multilingual-minilm" gui
```

Στην εφαρμογή μπορείτε να αποθηκεύσετε τον απόλυτο κατάλογο μοντέλου στις ρυθμίσεις AI. Για CLI/API, δώστε `--semantic-path` πριν από την υποεντολή. Απαιτείται το πλήρες μοντέλο με `modules.json`, tokenizer και `model.safetensors`. Χρησιμοποιείτε μόνο έμπιστα τοπικά μοντέλα. Μην ανεβάζετε βάρη, ιδιωτικά έγγραφα, βάσεις ή API keys στο repository. Διατηρήστε τις άδειες τρίτων πακέτων στη διανομή και συμβουλευτείτε την άδεια Apache-2.0 του επιλεγμένου μοντέλου πριν από τυχόν αναδιανομή του.

## Έλεγχος έκδοσης και αντιμετώπιση προβλημάτων

- `DocuMind.exe --version`: 1.1.0.
- Αποτυχία φόρτωσης DLL ή dynamic import: κρατήστε την έξοδο του build, το `build/DocuMind-Semantic/DocuMind/warn-DocuMind.txt` εφόσον υπάρχει και το log του προσωρινού data directory. Μην απενεργοποιείτε antivirus ή μηχανισμούς ασφαλείας.
- Αποτυχία μοντέλου: ελέγξτε τον απόλυτο κατάλογο και ότι περιέχει τα πλήρη αρχεία του μοντέλου.
- Εκτελέστε έλεγχο GUI, API και offline inference σε ανεξάρτητο Windows μηχάνημα ή VM χωρίς Python. Το προσωρινό smoke test στον υπολογιστή ανάπτυξης δεν υποκαθιστά αυτόν τον έλεγχο.
- Το OCR δεν περιλαμβάνεται στα δύο προφίλ. Η παραγωγή απαντήσεων μέσω Ollama είναι προαιρετική και δεν αποτελεί μέρος του semantic acceptance.

## Συντομεύσεις

Οι συντομεύσεις της εφαρμογής παραμένουν αμετάβλητες. Ctrl+L εφαρμογή μοντέλων, Ctrl+K εστίαση ερώτησης, Ctrl+O εισαγωγή, Ctrl+S εξαγωγή, Ctrl+T θέμα, Ctrl+E αξιολόγηση.
