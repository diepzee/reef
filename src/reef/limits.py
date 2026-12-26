"""Limits shared by storage, methods and tool descriptions."""

#: The most engrams written in one call.
MAX_BATCH = 20

#: The most things tagged in one tool call.
TAG_BATCH = 20

#: The most things tagged at once on the website. Each engram among them makes a
#: version, and holds up other saves in its space meanwhile.
TAG_BATCH_WEB = 100

#: The longest tag in characters. The longest in use had 22 (December 2026).
TAG_CHARS = 60

#: The most tags on one thing.
TAGS_MAX = 30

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

#: The longest source of an artifact in characters. Claude stops handing a tool
#: result to a screen at about 150,000; changing this needs no migration.
ARTIFACT_SOURCE_CHARS = 100_000

#: Artifact title column width in characters; changing it needs a migration.
ARTIFACT_TITLE_CHARS = 200

#: Artifact description column width in characters; changing it needs a migration.
ARTIFACT_DESCRIPTION_CHARS = 2_000
