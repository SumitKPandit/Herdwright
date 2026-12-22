// The Copy button beside the setup command ships hidden: without this script the command is still there to select.
if (navigator.clipboard) {
  for (const button of document.querySelectorAll("button.copy")) {
    button.hidden = false;
    button.addEventListener("click", () => {
      navigator.clipboard.writeText(button.previousElementSibling.textContent.trim()).then(() => {
        button.textContent = "Copied";
      });
    });
  }
}
