"""Punto di avvio per PyInstaller."""
import sys

from bordero.certs import check, use_bundled_certs

use_bundled_certs()        # prima di qualunque richiesta (sul Mac è indispensabile)

if __name__ == "__main__":
    if "--check-ssl" in sys.argv:      # controllo usato dalla compilazione
        sys.exit(check())
    from bordero.gui import main
    main()
