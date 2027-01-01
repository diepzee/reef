/** Progressive enhancement only: links and full article text work without JS. */
const search = document.querySelector('[data-publication-search]');
if (search) {
  const rows = [...document.querySelectorAll('[data-publication]')];
  const count = document.querySelector('[data-search-count]');
  const empty = document.querySelector('[data-search-empty]');
  search.closest('label').hidden = false;
  count.hidden = false;
  search.addEventListener('input', () => {
    const words = search.value.toLocaleLowerCase().trim().split(/\s+/).filter(Boolean);
    let matches = 0;
    for (const row of rows) {
      const text = `${row.textContent} ${row.dataset.searchText}`.toLocaleLowerCase();
      row.hidden = !words.every(word => text.includes(word));
      if (!row.hidden) matches++;
    }
    count.textContent = `${matches} ${matches === 1 ? 'page' : 'pages'}`;
    empty.hidden = matches !== 0;
  });
}
if (matchMedia('(max-width: 720px)').matches) {
  document.querySelectorAll('.article-layout details').forEach(toc => { toc.open = false; });
}
