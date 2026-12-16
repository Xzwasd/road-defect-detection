export default function ({parentElement, data, setTriggerValue}) {
  const {photos, palette, base} = data;
  const root = parentElement.querySelector(".rv-gallery");
  const find = selector => root.querySelector(selector);
  const el = (tag, cls, label) => {
    const node = document.createElement(tag);
    node.className = cls;
    if (label !== undefined) node.textContent = label;
    return node;
  };
  const catalog = find(".rv-catalog"), viewer = find(".rv-lightbox");
  const search = find("input"), presence = find("select"), more = find(".rv-more");
  const grid = find(".rv-catalog .rv-grid"), preview = find(".rv-preview .rv-grid");
  const types = new Set();
  let filtered = photos, active = photos, position = 0, scroll = 0;
  // Keep the catalogue and its original numbering independent of the highlights.
  const ranked = photos.filter(photo => photo.boxes.length).map(photo => ({
    ...photo, best: photo.boxes.reduce((score, box) => Number.isFinite(box.confidence) ? Math.max(score, box.confidence) : score, -1)
  })).sort((a,b) => b.best - a.best);
  const pageSize = 24;
  find(".rv-total").textContent = photos.length;

  // The JPEG already contains the boxes. Hit-test with the actual displayed dimensions.
  function frame(photo, large, direction) {
    const area = el("div", "rv-frame");
    const [w,h] = photo.size;
    area.style.setProperty("--ratio", String(w/h));
    const image = el("img", "rv-image");
    image.alt = photo.name;
    image.loading = large ? "eager" : "lazy";
    image.decoding = "async";
    if (direction) {
      image.onload = () => { image.dataset.direction = direction; };
    }
    image.src = base + (large ? "" : "thumb-") + photo.file;
    const hint = el("span", "rv-tooltip");
    hint.hidden = true;
    area.append(image, hint);
    area.onpointerleave = () => hint.hidden = true;
    area.onpointermove = event => {
      const r = image.getBoundingClientRect();
      const x = event.clientX-r.left, y = event.clientY-r.top;
      let nearest = null, distance = 8;
      for (const box of photo.boxes) {
        const [l,t,right,b] = box.bbox.map((n,i) => n * (i%2 ? r.height/h : r.width/w));
        if (x < l-7 || x > right+7 || y < t-7 || y > b+7) continue;
        const d = Math.min(Math.abs(x-l), Math.abs(x-right), Math.abs(y-t), Math.abs(y-b));
        if (d < distance) { distance = d; nearest = box; }
      }
      hint.hidden = !nearest;
      if (!nearest) return;
      const defect = palette[nearest.class_id];
      hint.textContent = defect.label + " · " + (Number.isFinite(nearest.confidence) ? Math.round(100 * nearest.confidence) + "%" : "без оценки YOLO");
      if (nearest.decision === "pending") hint.textContent += " · не проверено";
      if (nearest.decision === "confirmed") hint.textContent += " · подтверждено";
      hint.style.borderLeftColor = defect.color;
      hint.style.left = Math.max(0, Math.min(x+10, r.width-hint.offsetWidth)) + "px";
      hint.style.top = (y > 45 ? y-hint.offsetHeight-9 : y+10) + "px";
    };
    return area;
  }

  function show(index) {
    const direction = viewer.open && active.length > 1 ? (index < position ? "prev" : "next") : null;
    position = (index+active.length) % active.length;
    const photo = active[position];
    find(".rv-name").textContent = photo.name;
    find(".rv-index").textContent = (position+1) + " / " + active.length;
    find(".rv-stage").replaceChildren(frame(photo, true, direction));
    find(".rv-prev").disabled = find(".rv-next").disabled = active.length < 2;
    if (review) review.hidden = !photo.id;
    if (!viewer.open) viewer.showModal();
  }
  viewer.onkeydown = event => {
    if (event.key === "ArrowRight" || event.key === "ArrowLeft") {
      event.preventDefault();
      show(position+(event.key === "ArrowRight" ? 1 : -1));
    }
  };
  find(".rv-next").onclick = () => show(position+1);
  find(".rv-prev").onclick = () => show(position-1);
  find(".rv-close").onclick = () => viewer.close();
  const review = find(".rv-review");
  if (review && setTriggerValue) review.onclick = () => {
    const id = active[position].id;
    if (id) { viewer.close(); if (catalog.open) catalog.close(); setTriggerValue("review", id); }
  };
  viewer.onclose = () => find(".rv-stage").replaceChildren();

  function card(photo, index, full) {
    const button = el("button","rv-card");
    button.type = "button";
    button.title = photo.name;
    const media = el("div","rv-media");
    media.append(frame(photo, false));
    const caption = el("div","rv-caption");
    caption.append(el("span","rv-file",photo.name));
    if (!full && photo.best >= 0) {
      const badge = el("span", "rv-score", (photo.best * 100).toFixed(1) + "%");
      badge.title = "Максимальная уверенность модели";
      caption.append(badge);
    }
    for (const id of new Set(photo.boxes.map(box => box.class_id))) {
      caption.append(dot(id));
    }
    button.append(media, caption);
    button.onclick = () => {
      active = full ? filtered : ranked;
      show(index);
    };
    return button;
  }

  function dot(id) {
    const node = el("i", "rv-dot");
    node.style.backgroundColor = palette[id].color;
    return node;
  }

  function legend(parent, interactive) {
    const nodes = [];
    if (!parent.closest(".rv-nav")) nodes.push(el("strong","","Типы дефектов"));
    for (const id of [4,2,0,1,3]) {
      const row = el(interactive ? "button" : "div", "rv-key");
      row.append(dot(id), document.createTextNode(palette[id].label));
      if (interactive) {
        row.type = "button";
        row.setAttribute("aria-pressed","false");
        row.onclick = () => {
          if (types.has(id)) types.delete(id);
          else { types.add(id); presence.value = "yes"; }
          apply();
        };
      }
      nodes.push(row);
    }
    if (interactive) nodes.push(el("small","","Выберите один или несколько типов"));
    parent.replaceChildren(...nodes);
  }

  function appendPage() {
    const start = grid.childElementCount;
    filtered.slice(start,start+pageSize).forEach((photo,i) => grid.append(card(photo,start+i,true)));
    more.hidden = grid.childElementCount >= filtered.length;
  }

  function apply() {
    const query = search.value.toLocaleLowerCase().trim();
    filtered = photos.filter(photo => {
      if (!photo.name.toLocaleLowerCase().includes(query)) return false;
      if (presence.value === "yes" && !photo.boxes.length) return false;
      if (presence.value === "no" && photo.boxes.length) return false;
      return !types.size || photo.boxes.some(d => types.has(d.class_id));
    });
    [...catalog.querySelectorAll(".rv-key")].forEach((row,i) =>
      row.setAttribute("aria-pressed", String(types.has([4,2,0,1,3][i]))));
    find(".rv-count").textContent = filtered.length + " из " + photos.length;
    const empty = catalog.querySelector(".rv-empty");
    empty.hidden = filtered.length !== 0;
    empty.querySelector("span").textContent = presence.value === "yes" && !query && !types.size
      ? "Снимков с дефектами нет." : "По вашему запросу ничего не найдено.";
    grid.replaceChildren();
    appendPage();
    catalog.scrollTop = 0;
  }
  search.oninput = apply;
  presence.onchange = () => { if (presence.value !== "yes") types.clear(); apply(); };
  function reset(filter) {
    search.value = "";
    presence.value = filter;
    types.clear();
    apply();
  }
  find(".rv-reset").onclick = () => reset("yes");
  find(".rv-show-all").onclick = () => reset("all");
  more.onclick = appendPage;
  find(".rv-all").onclick = () => {
    if (!grid.childElementCount) apply();
    catalog.showModal();
    catalog.scrollTop = scroll;
  };
  find(".rv-back").onclick = () => { scroll = catalog.scrollTop; catalog.close(); };
  catalog.oncancel = () => { scroll = catalog.scrollTop; };
  legend(find(".rv-preview .rv-legend"),false);
  legend(find(".rv-catalog .rv-legend"),true);
  legend(find(".rv-nav .rv-legend"),false);
  if (!ranked.length) {
    find(".rv-preview").replaceChildren(el("div", "rv-empty",
      "Дефекты не обнаружены. Чтобы увидеть снимки, откройте «Смотреть все» и выберите «Все фотографии»."));
    return;
  }
  let columns = 0;
  const observer = new ResizeObserver(() => {
    const count = Math.min(3, Math.max(1, Math.floor((preview.clientWidth+16)/232)));
    if (columns === count) return;
    columns = count;
    preview.style.gridTemplateColumns = "repeat("+count+", minmax(0,1fr))";
    preview.replaceChildren(...ranked.slice(0,count).map((photo,i) => card(photo,i,false)));
  });
  observer.observe(preview);
  return () => observer.disconnect();
}
