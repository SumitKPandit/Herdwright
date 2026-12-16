// Draws one reply block posted by the window: a Mermaid diagram in the window's colours, or an HTML snippet (plan
// T422, Q1a). Plain JavaScript, copied as it is (as theme.js). It runs in a sandboxed frame with an opaque origin and
// no popups, so it reaches neither the window nor the app; it sends back only its height and the web address of a
// link the user clicked, which the window opens in the system browser (Q1201). An html block's own scripts run.
let drawn = 0;

addEventListener("message", async (event) => {
  if (event.source !== parent) return;
  const { kind, source, colors } = event.data ?? {};
  document.documentElement.style.setProperty("--ink", colors?.ink ?? "inherit");
  document.documentElement.style.setProperty("--accent", colors?.accent ?? "currentColor"); // a link in the window's accent (design N5)
  document.documentElement.style.colorScheme = colors?.dark ? "dark" : "light"; // as the window's, or Chromium paints it opaque
  if (typeof source !== "string") return; // a theme change for an html block: its colours only, its scripts not run again
  try {
    if (kind === "mermaid") {
      await document.fonts.load('15px "Red Hat Text"').catch(() => {}); // Mermaid measures its labels in the face they are drawn in; without it, the fallback
      mermaid.initialize({ startOnLoad: false, securityLevel: "strict", theme: "base", themeVariables: themeOf(colors), fontSize: 14,
        // drawn at the size shown, so its labels are not scaled down to fit (design N4)
        quadrantChart: { chartWidth: 320, chartHeight: 320, pointLabelFontSize: 13 }, xyChart: { height: 280 } });
      document.body.innerHTML = (await mermaid.render(`diagram-${++drawn}`, source)).svg;
    } else {
      document.body.innerHTML = source;
      for (const old of document.body.querySelectorAll("script")) { // innerHTML does not run scripts: the block's own JS may
        const script = document.createElement("script");
        for (const { name, value } of old.attributes) script.setAttribute(name, value);
        script.textContent = old.textContent;
        old.replaceWith(script);
      }
    }
  } catch (error) {
    const pre = document.createElement("pre");
    pre.textContent = `${source}\n\n${error?.message ?? error}`;
    document.body.replaceChildren(pre);
  }
  postHeight();
});

/** Mermaid's variables from the window's colours (hex, as Mermaid computes shades from them). */
function themeOf(c = {}) {
  return {
    darkMode: Boolean(c.dark), background: c.paper, fontFamily: '"Red Hat Text", ui-sans-serif, sans-serif',
    edgeLabelBackground: c.paper, clusterBkg: c.paper2, titleColor: c.ink,
    primaryColor: c.paper2, primaryTextColor: c.ink, primaryBorderColor: c.accent, lineColor: c.muted,
    secondaryColor: c.accentSoft, tertiaryColor: c.paper3, textColor: c.ink, noteBkgColor: c.accentSoft,
    noteTextColor: c.ink, noteBorderColor: c.rule,
    quadrant1Fill: c.accentSoft, quadrant2Fill: c.paper2, quadrant3Fill: c.paper3, quadrant4Fill: c.paper2,
    quadrantPointFill: c.accent, quadrantTitleFill: c.ink, quadrantXAxisTextFill: c.muted, quadrantYAxisTextFill: c.muted,
    xyChart: { backgroundColor: c.paper, titleColor: c.ink, xAxisLabelColor: c.muted, yAxisLabelColor: c.muted,
      xAxisLineColor: c.rule, yAxisLineColor: c.rule, plotColorPalette: [c.accent, c.muted, c.ink].join(",") },
  };
}

addEventListener("click", (event) => {
  if (!event.isTrusted) return; // a block's script clicking its own link is not the user (review S1575)
  const link = event.target instanceof Element && event.target.closest("a[href]");
  if (!link) return;
  event.preventDefault();
  if (/^https?:$/.test(link.protocol)) parent.postMessage({ link: link.href }, "*");
});

function postHeight() {
  parent.postMessage({ height: Math.ceil(document.documentElement.getBoundingClientRect().height) }, "*");
}

new ResizeObserver(postHeight).observe(document.documentElement);
