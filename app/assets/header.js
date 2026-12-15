export default function ({parentElement, data, setTriggerValue}) {
  const button = parentElement.querySelector(".rv-settings");
  const root = document.documentElement;
  // Page-level flag survives Streamlit reruns but resets on a new navigation.
  if (!root.dataset.rvEntered) {
    root.dataset.rvEntered = "true";
    const brand = parentElement.querySelector(".rv-brand");
    if (matchMedia("(prefers-reduced-motion: no-preference)").matches) {
      brand.classList.add("rv-intro");
      brand.querySelector(".rv-word").addEventListener("animationend",
        () => brand.classList.remove("rv-intro"), {once: true});
    }
  }
  const theme = data?.theme || localStorage.getItem("rv-theme") || "light";
  root.dataset.rv = theme;
  if (data?.theme) localStorage.setItem("rv-theme", theme);
  button.onclick = () => setTriggerValue("settings", theme);

  // Plotly routes pointer events through an overlay. Bind to the current
  // chart only while the pointer is over it, including after filter reruns.
  let current, active;
  function clear() {
    active?.classList.remove("rv-hot");
    active = null;
  }
  function highlight({points}) {
    clear();
    const point = points[0];
    if (!point) return;
    const {curveNumber, pointNumber, data} = point;
    if (data.type === "pie") {
      active = current.querySelectorAll(".slice .surface")[pointNumber];
    } else if (data.type === "bar") {
      const trace = current.querySelectorAll(".barlayer .trace")[curveNumber];
      active = trace?.querySelectorAll(".point path")[pointNumber];
    } else {
      active = current.querySelectorAll(".scatterlayer .points .point")[pointNumber];
    }
    active?.classList.add("rv-hot");
  }
  function detach() {
    clear();
    current?.removeListener?.("plotly_hover", highlight);
    current?.removeListener?.("plotly_unhover", clear);
    current?.removeEventListener("pointerleave", detach);
    current = null;
  }
  function enter(event) {
    const plot = event.target.closest(".st-key-rv_charts .js-plotly-plot");
    if (!plot?.on || current === plot) return;
    detach();
    current = plot;
    plot.on("plotly_hover", highlight);
    plot.on("plotly_unhover", clear);
    plot.addEventListener("pointerleave", detach);
  }
  document.addEventListener("pointerover", enter, true);
  return () => {
    document.removeEventListener("pointerover", enter, true);
    detach();
  };
}
