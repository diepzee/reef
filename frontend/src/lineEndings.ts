/** Whether every line of a text ends the Windows way (`\r\n`). */
export const onlyWindowsEndings = (text: string): boolean =>
  text.includes("\r\n") && !/(?:^|[^\r])\n/.test(text);
