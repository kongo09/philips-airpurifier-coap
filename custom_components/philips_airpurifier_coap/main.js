const DOMAIN = "philips_airpurifier_coap";

const ICON_STORE = {};

const PREFIXES = {
  pap: "pap",
};

const PATH_CLASSES = {
  "fa-primary": "primary",
  "fa-secondary": "secondary",
  primary: "primary",
  secondary: "secondary",
};

const preProcessIcon = async (iconSet, iconName) => {
  // Ignore an old "#format" suffix (e.g. "pap:power_button#fullcolor").
  const [icon] = iconName.split("#");
  const data = await fetch(`/${DOMAIN}/icons/${iconSet}/${icon}.svg`);
  if (!data.ok) {
    console.warn(`${DOMAIN}: unknown icon "${iconSet}:${icon}"`);
    return { path: "" };
  }
  const text = await data.text();
  const parser = new DOMParser();
  const doc = parser.parseFromString(text, "text/html");
  const svg = doc.querySelector("svg");
  if (!svg) return { path: "" };

  const viewBox = svg.getAttribute("viewBox") || undefined;
  let path = "";
  const paths = {};
  for (const pth of doc.querySelectorAll("path")) {
    const d = pth.getAttribute("d") || "";
    path += d;
    const cls = PATH_CLASSES[pth.classList[0]];
    if (cls) paths[cls] = (paths[cls] || "") + d;
  }

  // Duotone icons: Home Assistant draws `secondaryPath` itself
  // (--icon-secondary-color, --icon-secondary-opacity).
  if (paths.primary && paths.secondary) {
    return { path: paths.primary, secondaryPath: paths.secondary, viewBox };
  }
  return { path, viewBox };
};

const getIcon = (iconSet, iconName) => {
  const key = `${iconSet}:${iconName.split("#")[0]}`;
  if (!ICON_STORE[key]) {
    ICON_STORE[key] = preProcessIcon(iconSet, iconName).catch(() => {
      delete ICON_STORE[key];
      return { path: "" };
    });
  }
  return ICON_STORE[key];
};

const getIconList = async (iconSet) => {
  const data = await fetch(`/${DOMAIN}/list/${iconSet}`);
  const text = await data.text();
  return JSON.parse(text);
};

// Register through Home Assistant's custom icon API only. Earlier versions also
// replaced ha-icon._setCustomPath and patched ha-svg-icon; that replacement never
// set _secondaryPath, so every other custom icon set lost its second path.
window.customIcons = window.customIcons || {};
window.customIcons[PREFIXES.pap] = {
  getIcon: (iconName) => getIcon(PREFIXES.pap, iconName),
  getIconList: () => getIconList(PREFIXES.pap),
};
