export default function ({parentElement, data, setTriggerValue}) {
  const button = parentElement.querySelector(".rv-settings");
  const root = document.documentElement;
  const theme = data?.theme || localStorage.getItem("rv-theme") || "light";
  root.dataset.rv = theme;
  if (data?.theme) localStorage.setItem("rv-theme", theme);
  button.onclick = () => setTriggerValue("settings", theme);
}
