// A line over the page for a moment. The page has the box for it: <div class="toast" id="toast">.

const box = document.getElementById("toast");
let timer = null;

export function toast(words, ms = 3500) {
  box.textContent = words;
  box.classList.add("show");
  clearTimeout(timer);
  timer = setTimeout(() => box.classList.remove("show"), ms);
}
