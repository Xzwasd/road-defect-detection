export default function ({parentElement}) {
  const button = parentElement.querySelector("button");
  const root = document.documentElement;
  const apply = dark => {
    root.dataset.rv = dark ? "dark" : "light";
    button.title = dark ? "Светлая тема" : "Тёмная тема";
    button.setAttribute("aria-label",button.title);
    button.setAttribute("aria-pressed",String(dark));
    button.querySelector(".sun").hidden = !dark;
    button.querySelector(".moon").hidden = dark;
  };
  apply(localStorage.getItem("rv-theme") === "dark");
  button.onclick = () => {
    apply(root.dataset.rv !== "dark");
    localStorage.setItem("rv-theme", root.dataset.rv);
  };
}
