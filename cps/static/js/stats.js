/* Carrel statistics: point at a cell and the line above its chart reads it.

   One line per chart instead of a floating box, in keeping with the page's
   instrument voice. Works by mouse, keyboard focus and tap. Without this
   script the charts, their captions and their totals all still stand. */
(function () {
  "use strict";

  var blocks = document.querySelectorAll(".statistics .stat-block");
  Array.prototype.forEach.call(blocks, function (block) {
    var line = block.querySelector("[data-readout]");
    if (!line) return;
    var resting = line.textContent;

    function read(event) {
      var cell = event.target.closest("[data-tip]");
      line.textContent = cell ? cell.getAttribute("data-tip") : resting;
      line.classList.toggle("is-reading", Boolean(cell));
    }

    function rest() {
      line.textContent = resting;
      line.classList.remove("is-reading");
    }

    block.addEventListener("mouseover", read);
    block.addEventListener("focusin", read);
    block.addEventListener("click", read);
    block.addEventListener("mouseleave", rest);
    block.addEventListener("focusout", rest);
  });
})();
