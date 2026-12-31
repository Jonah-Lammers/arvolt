# Arvolt-App (iPhone und iPad)

Native iOS-Hülle um die Webapp. `../frontend` wird **unverändert** in die App
gepackt; Änderungen an der Website sind nach dem nächsten Build auch in der App.

- `web/app.css`, `web/app.js`: App-Darstellung (Vollbildkarte, Suche oben,
  Ergebnisse als ziehbares Sheet) und Verbindung zu den nativen Funktionen.
  Die Analyse selbst bleibt in `frontend/js/land.js`.
- `ios/Arvolt/AppSchemeHandler.swift`: liefert die Seiten aus der App und
  leitet `/api/…` an den Server weiter.
- `ios/Arvolt/MainViewController.swift`: Standort, Teilen, externe Links,
  Verbindungsprüfung.

`backend/tests/test_app_layer.py` schlägt an, wenn in `land.js` etwas
umbenannt wird, das die App braucht.

## Im Simulator starten

```bash
cd backend && .venv/bin/uvicorn main:app --port 8000
```

Dann `app/ios/Arvolt.xcodeproj` in Xcode öffnen, ein iPhone wählen, ▶.

## Auf dem eigenen iPhone testen

Der Mac ist der Server; iPhone und Mac müssen im selben WLAN sein. Der Server
ist dabei für alle Geräte in diesem Netz erreichbar.

```bash
cd backend && .venv/bin/uvicorn main:app --host 0.0.0.0 --port 8000
```

In Xcode das iPhone wählen, ▶. Beim ersten Start „Keine Verbindung“: dort
`http://<Name-des-Macs>.local:8000` eintragen (Systemeinstellungen → Allgemein
→ Freigaben). Dieses Feld gibt es nur in Debug-Builds.

## Vor der Veröffentlichung im App Store

- Backend öffentlich betreiben. Release-Builds nutzen `https://arvolt.de`
  (Build-Einstellung `ARVOLT_SERVER_URL`); auch geteilte Links zeigen dorthin.
- Apple Developer Program, Datenschutzangaben in App Store Connect.
- Datenschutzerklärung um die App ergänzen: Der Standort wird nur nach Tippen
  auf den Standort-Knopf abgefragt und als Suchpunkt an den Server geschickt.
