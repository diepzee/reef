"""Limits shared by storage, methods and tool descriptions."""

#: The most engrams written in one call.
MAX_BATCH = 20

#: File name column width in characters; changing it needs a migration.
FILENAME_CHARS = 512

#: Content type column width in characters; changing it needs a migration.
MIME_CHARS = 255

#: Folder name column width in characters; changing it needs a migration.
FOLDER_NAME_CHARS = 120

#: Deepest nesting of folders inside a space, counting from 1 at the root.
FOLDER_MAX_DEPTH = 8

#: The shortest signing secret for session cookies and staged tokens.
MIN_SECRET_LENGTH = 64
