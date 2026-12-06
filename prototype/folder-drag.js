export function bindFolderDrag(dialog, onDrop) {
  let folderDrag;

  dialog.addEventListener("pointerdown", (event) => {
    const source = event.target.closest('.source-end[data-draggable="true"]');
    if (!source || event.button !== 0 || !event.isPrimary) return;
    const route = source.closest("[data-transfer-route]");
    source.setPointerCapture(event.pointerId);
    folderDrag = { source, route, pointerId: event.pointerId, x: event.clientX, y: event.clientY };
  });

  dialog.addEventListener("pointermove", (event) => {
    const drag = folderDrag;
    if (!drag || event.pointerId !== drag.pointerId) return;
    if (!drag.ghost && Math.hypot(event.clientX - drag.x, event.clientY - drag.y) > 10) {
      drag.ghost = drag.source.querySelector(".folder").cloneNode();
      drag.ghost.classList.add("folder-ghost");
      drag.route.append(drag.ghost);
      drag.route.classList.add("dragging");
    }
    if (!drag.ghost) return;
    drag.ghost.style.left = `${event.clientX}px`;
    drag.ghost.style.top = `${event.clientY}px`;
    drag.route.classList.toggle("drag-over", overDestination(event, drag.route));
  });

  function overDestination(event, route) {
    const box = route.querySelector(".destination-end").getBoundingClientRect();
    return event.clientX >= box.left && event.clientX <= box.right
      && event.clientY >= box.top && event.clientY <= box.bottom;
  }

  function finishDrag(event) {
    const drag = folderDrag;
    if (!drag || event.pointerId !== drag.pointerId) return;
    folderDrag = null;
    drag.ghost?.remove();
    drag.route.classList.remove("dragging", "drag-over");
    if (event.type === "pointerup" && drag.ghost && overDestination(event, drag.route)) {
      onDrop(drag.route.dataset.transferRoute);
    }
  }

  dialog.addEventListener("pointerup", finishDrag);
  dialog.addEventListener("pointercancel", finishDrag);
  dialog.addEventListener("lostpointercapture", finishDrag);
}
