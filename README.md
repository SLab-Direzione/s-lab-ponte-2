# s-lab-ponte-2

Ponte di revisione automatica fra due fornitori: Claude propone una richiesta
di modifica, Gemini la revisiona in modo indipendente ad ogni aggiornamento,
secondo le regole in `SPECIFICA.md`.

Il revisore richiama Gemini al massimo 2 volte per richiesta di modifica;
oltre tale limite la richiesta viene segnata come non revisionabile e decide
il proprietario del repository.

Nessuna unione avviene senza l'approvazione del proprietario.
