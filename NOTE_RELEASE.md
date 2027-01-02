## Borderò 0.5.3

**Più liste in una sola**
- In **«o 📄 Lista»** puoi scegliere **più file insieme** (Ctrl o Cmd + clic), anche di programmi diversi (Traktor, VirtualDJ, Rekordbox, CSV…): diventano una sola lista.
- **Altro → «📄 Aggiungi un'altra lista…»**: aggiunge una lista a quella già aperta, senza ripartire da zero.
- **Altro → «Doppioni tra le liste»**: **Tieni** (un brano che c'è in due liste compare due volte, così conti i passaggi) oppure **Elimina** (ogni brano una volta sola; scegliendolo, i doppioni già in lista si tolgono subito). La scelta resta salvata.
- **Rekordbox .xml**: nella finestra «Scegli la playlist» puoi selezionarne **più di una** (Ctrl o Cmd + clic).
- In alto vedi quali liste sono aperte («Liste: 3 file (…)»). Con «3 Salva lista» salvi la lista unica.
- Corretto: togliendo un brano che compariva due volte, a volte sparivano le righe sbagliate.

## Borderò 0.5.2

**Apri direttamente la cronologia della serata** – il pulsante «o CSV» ora si chiama **«o 📄 Lista»** e apre anche:
- **Traktor**: il file .nml della serata (Documenti › Native Instruments › Traktor … › History). Entrano solo i brani suonati, non quelli ascoltati in cuffia, nell'ordine della serata.
- **VirtualDJ**: il file .m3u della serata (Documenti › VirtualDJ › History), con artista, titolo, remix e durata.
- **Rekordbox**: la cronologia esportata come testo (.txt) oppure il file .xml della collezione; se nell'xml ci sono più playlist si apre la finestra **«Scegli la playlist»** (propone l'ultima cronologia).
- **Playlist .m3u / .m3u8** di qualunque programma. Serato, Engine DJ e gli altri: come prima, la cronologia esportata in CSV.
- Se il file del brano c'è su questo computer, Borderò lo legge come con le cartelle (tag e copertine funzionano); se non c'è, usa titolo e artista scritti nella lista.

**Aspetto Windows 98** – in «⋯ Altro → Aspetto» puoi scegliere tra **Scuro** (quello di sempre) e **Windows 98**: sfondo grigio, pulsanti e caselle in rilievo, intestazioni come in Esplora risorse, selezione blu scuro, liste bianche e niente emoji nei pulsanti. La scelta resta salvata e si vede alla prossima apertura di Borderò (la barra del titolo della finestra resta quella del sistema).

**Dalla 0.5.1:**

**Copertine a scelta:**
- **Tasto destro → «🖼 Aggiungi copertina…»** sui brani selezionati (uno o più): si apre la finestra **«Scegli la copertina»** con le miniature trovate su Cover Art Archive e Discogs (fino a 8, con fonte e dimensioni, per esempio «Discogs 1200×1200»). Clicca quella che vuoi (o doppio clic), oppure «Salta»; con più brani anche «Ferma».
- Se il brano ha già una copertina la vedi a sinistra come «Attuale» e puoi **sostituirla** («Sostituisci con questa»).
- **Altro → Copertine…** (tutta la lista, solo i brani senza copertina): se trova più di una copertina ti fa scegliere; se ne trova una sola la mette subito.
- Come prima, le copertine si scrivono solo nei file WAV, AIFF e MP3; cambiano solo i tag, non il suono.

**Dalla 0.5.0:**

**File chiamati «Titolo - Artista»** (senza tag, per esempio WAV): prima titolo e artista venivano invertiti.
- **Tasto destro → «⇄ Inverti titolo e artista»**, anche su più brani insieme: si correggono e vengono cercati subito.
- **Altro → «Nome dei file senza tag: Artista - Titolo / Titolo - Artista»**: scegli come sono chiamati i tuoi file; vale anche per la lista aperta. Non tocca i brani con i tag né quelli invertiti a mano.
- **Da solo:** se un brano letto dal nome del file non si trova, Borderò prova anche al contrario; se così lo trova, scambia titolo e artista (giallo, con la nota «erano invertiti nel nome del file», da controllare).

**Correzioni:**
- **Aggiornamento automatico su Windows:** niente più «Accesso negato». Il file scaricato ha la versione nel nome, se Windows lo blocca un momento si riprova, e gli installer vecchi rimasti vengono tolti. (Per passare a questa versione, se l'aggiornamento automatico dà ancora errore, scaricala a mano una volta: dalle prossime funziona.)
- **Barra dei pulsanti:** con la finestra stretta «⋯ Altro» non è più schiacciato; la finestra non si stringe più dei pulsanti. «anche i non spuntati» ora si chiama «+ non spuntati».

**Dalla 0.4.9 – pulsante «Fonti»** (accanto a «Cerca autori»): accendi e spegni Discogs, MusicBrainz, Genius e Gemini. Se una fonte si blocca (occupata, non risponde, token sbagliato, limite esaurito) **si spegne da sola**: un messaggio dice il motivo, la ricerca continua con le altre fonti e il pulsante diventa «⚠ Fonti (1 spenta)». Nel menu vedi il motivo e la riaccendi con un clic; i brani non cercati lì vengono cercati alla ricerca successiva. Anche MusicBrainz che non risponde («timed out») non ferma più la ricerca. «Usa Gemini…» è passato da Altro a Fonti.
**Dalla 0.4.8 – correzioni:**
- **MusicBrainz occupato** («server busy», errore 503): prima la ricerca si fermava. Ora Borderò aspetta di più (quanto chiede MusicBrainz, fino a un minuto) e rallenta; se resta occupato, la ricerca continua con Discogs, Genius e Gemini, con un solo avviso. I brani saltati restano «MusicBrainz occupato: verrà riprovato» e alla prossima «Cerca autori» vengono ricercati.
- **Gemini:** Google ha ritirato per le chiavi nuove i modelli 2.5 Flash (errore 404). Ora si usa per primo Gemini 3.5 Flash-Lite; i modelli ritirati si provano una volta sola e poi si saltano. Se la ricerca web di Gemini ha esaurito la quota gratuita, per il resto della ricerca si va subito senza (prima si riprovava a ogni brano). Registro degli errori molto più corto.

**Dalla 0.4.7:**
- **Archivio dei brani sicuri:** i brani che confermi tu (corretti nel riquadro o resi verdi con «Rendi attendibile») vengono salvati; quando ricompaiono, da qualunque cartella o CSV (anche con «grid&edit» nel titolo), sono subito verdi e la ricerca li salta. Le conferme già fatte prima (brani corretti a mano in memoria) entrano da sole. «➕ Aggiungi i verdi della lista» mette nell'archivio tutti i verdi della lista, dopo una conferma. Gestione da Altro → «Archivio brani sicuri…»: cerca, togli, esporta e importa (per portarlo tra Windows e Mac).
- **Contatore del tempo** durante la ricerca («⏱ 1:23»), alla fine il totale e i secondi per brano.

**Dalla 0.4.6 – correzione bug Intel:**

**Correzione per Mac (Intel, e anche Apple Silicon):** l'app per Mac non trovava i certificati HTTPS, quindi ogni collegamento falliva con «CERTIFICATE_VERIFY_FAILED»: Discogs, MusicBrainz, Genius, Gemini e l'aggiornamento automatico non funzionavano (token e chiavi sembravano sbagliati anche se erano giusti). Ora i certificati sono inclusi nell'app, e ogni compilazione controlla che l'app costruita si colleghi davvero.

*Sul Mac la 0.4.5 non può aggiornarsi da sola (aveva proprio questo difetto): scarica questa versione a mano. Su Windows l'aggiornamento automatico funziona.*

**Dalla 0.4.5:**
- **Genius** come fonte di autori, dopo Discogs e MusicBrainz (ordine: Discogs → MusicBrainz → Genius → Gemini). Gli autori di Genius restano gialli (dati inseriti dagli utenti). Token gratuito in Altro → Impostazioni Token, con «Prova Genius»; link «Genius» nel riquadro del brano.
- **Filtro file lista** (Altro): quando salvi, toglie dai titoli parole come edit, beatgrid, grid, custom… (elenco modificabile) e, se vuoi, versioni e note da DJ. Nella lista dell'app i titoli restano come sono.

**Dalla 0.4:**
- **Aggiornamento in un clic:** all'avvio Borderò controlla se c'è una versione nuova e propone «Aggiorna» (Windows: scarica e avvia l'installer; Mac: scarica lo zip giusto in Download e lo apre). Anche da Altro → Controlla aggiornamenti. *Dalla 0.3.1 o prima va scaricata a mano un'ultima volta.*
- **Rendi attendibile (verde):** tasto destro sui brani che hai controllato.
- **Impostazioni Token:** il menu mostra lo stato di tutti i token (Discogs ✓/✗ · Gemini ✓/✗).

**Dalla 0.3.1 – correzione Gemini:** «limite gratuito raggiunto» anche senza averlo usato. Ora si usa prima Gemini 2.5 Flash (gratuito, con la ricerca Google); se Google dice «limite» per un modello si passa al successivo, e sul limite al minuto si aspetta e si riprova. «Prova Gemini» fa una richiesta vera e dice quale modello ha risposto.

**Novità della 0.3:** ricerca nell'ordine Discogs → MusicBrainz → Gemini; Gemini anche automatico per i brani che non si trovano; errori dei siti finalmente visibili (prima venivano nascosti) e registro degli errori; «Prova Discogs» e «Prova Gemini» nelle Impostazioni; menu del tasto destro sul brano con «Ripeti scansione».

Legge i brani delle cartelle scelte e prepara l'elenco con titoli e autori per il programma musicale (borderò SIAE).

**Come si usa: tre pulsanti, in ordine**
1. **Apri cartella**: mostra la lista dei brani (anche delle sottocartelle). Oppure **o CSV**: apre una lista di brani in CSV, per esempio la cronologia della serata esportata dal programma DJ (anche i file di Engine DJ con le righe scorse).
2. **Cerca autori**: cerca gli autori online, un brano alla volta; il brano che sta cercando è evidenziato. Mentre lavora il pulsante diventa «Ferma».
3. **Salva lista**: Excel, CSV, PDF o testo.

- Ogni brano ha la sua spunta (tutti spuntati all'inizio): nella lista salvata vanno solo gli spuntati. «Cerca autori» salta i non spuntati, a meno di «anche i non spuntati».
- Semaforo: verde autori sicuri, giallo da controllare, rosso mancanti.
- Le note da DJ nei titoli («grid», «edit», «custom», «1&2 Parte»…) vengono tolte solo per cercare.
- Autori dai tag dei file (MP3, FLAC, M4A, WAV, AIFF, OGG…), poi da Discogs (con il token), da MusicBrainz e, per i brani che non si trovano, con l'aiuto di Gemini (con la chiave): Gemini corregge titolo e artista e si ricerca con quei nomi. Gli autori trovati così restano gialli.
- Brano selezionato: correzione a mano e, se non si trova niente, link a SIAE, MusicBrainz e Discogs.
- Tasto destro sul brano: **Ripeti scansione**, Chiedi a Gemini, spunta, togli dalla lista.
- **Chiedi a Gemini** (a richiesta, dal riquadro del brano o dal tasto destro): Gemini cerca su internet e corregge titolo e artista scritti male, e trova l'opera originale di remix e cover; poi la ricerca riparte con i nomi corretti. Gemini non fornisce gli autori. Serve una chiave gratuita di Google AI Studio (Altro → Impostazioni).
- Nel menu «Altro»: aggiungere un'altra cartella, copertine, cercare di nuovo i selezionati, opzioni (anche «Usa Gemini per i brani che non si trovano»), Impostazioni Token con «Prova Discogs» e «Prova Gemini», registro degli errori, controllo degli aggiornamenti.
- I file audio non vengono modificati (tranne le copertine, se lo chiedi).

**Windows:** `Bordero_Windows_Setup.exe` (installer) o `Bordero_Windows.zip` (portatile, senza installazione).
**Mac:** `Bordero_Mac_AppleSilicon.zip` (M1–M4) o `Bordero_Mac_Intel.zip` (Mac con processore Intel); la prima volta tasto destro sull'app → Apri.
**Istruzioni:** `Bordero_Istruzioni.pdf` (sono anche dentro i pacchetti).
