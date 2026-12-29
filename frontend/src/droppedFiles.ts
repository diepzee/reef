/** What was dragged from the computer onto the page, with the contents of folders. */

/** Read every file of a dropped folder, including its subfolders. */
async function filesOf(entry: FileSystemEntry): Promise<File[]> {
  if (entry.isFile) {
    return [await new Promise<File>((resolve, reject) => (entry as FileSystemFileEntry).file(resolve, reject))];
  }
  const reader = (entry as FileSystemDirectoryEntry).createReader();
  const found: File[] = [];
  // A folder is read in portions; an empty portion means it is done.
  for (;;) {
    const portion = await new Promise<FileSystemEntry[]>((resolve, reject) => reader.readEntries(resolve, reject));
    if (!portion.length) return found;
    for (const child of portion) found.push(...await filesOf(child));
  }
}

/** Collect what was dragged in: loose files and the contents of folders. */
export async function droppedFiles(transfer: DataTransfer): Promise<File[]> {
  // Entries must be taken before the first await; the browser clears them after.
  const entries = Array.from(transfer.items ?? []).map(item => item.webkitGetAsEntry?.()).filter(entry => entry != null);
  // Only a folder needs the entries: Safari cannot always open a loose file through one.
  if (!entries.some(entry => entry.isDirectory)) return Array.from(transfer.files);
  return (await Promise.all(entries.map(filesOf))).flat();
}
