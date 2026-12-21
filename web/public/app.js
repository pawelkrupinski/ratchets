// Tabs: show the section the URL fragment names (the first one by default); a fragment naming an element inside a
// section (a row list) shows that section. Without this script every section shows.
const sections = [...document.querySelectorAll("section.tab")];
const links = [...document.querySelectorAll("nav a")];

function wantedSection() {
  const name = location.hash.slice(1);
  const inside = name === "" ? null : document.getElementById(name)?.closest("section.tab");
  return inside ?? sections.find((section) => section.id === `tab-${name}`) ?? sections[0];
}

function select() {
  const active = wantedSection();
  document.documentElement.classList.add("tabs");
  for (const section of sections) section.classList.toggle("active", section === active);
  for (const link of links) link.classList.toggle("active", link.dataset.tab === active?.id);
}

window.addEventListener("hashchange", select);
select();

// Per-kind and per-language groups: a toggle button opens or folds the sub-rows of its tbody (aria-expanded mirrors it).
document.addEventListener("click", (event) => {
  const button = event.target instanceof Element ? event.target.closest("button.toggle") : null;
  if (button === null) return;
  const open = button.closest("tbody.group").classList.toggle("open");
  button.setAttribute("aria-expanded", String(open));
});
