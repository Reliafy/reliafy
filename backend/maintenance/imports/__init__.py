"""Bringing records in from another system's spreadsheet: what every kind of sheet shares.

``fields.py`` says what each kind of sheet can hold; ``profiles.py`` which of a sheet's
columns feeds which field (a mapping, kept by name in the workspace); ``cells.py`` reads
dates, choices and paths out of cells; ``problems.py`` collects what's wrong, by row and
column; ``rehearsal.py`` runs the whole sheet on a throwaway copy and records it as one
event; and one module per kind (``history.py``) says what a row comes to.
``backend/maintenance/importer.py`` reads the file and runs them.
"""
