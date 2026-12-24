import { AxiosError } from "axios";
import { api } from "./api";
import { mergeUiThemes, type UiThemes } from "./theme";

/** Load saved portal themes (uses GET /school when logged in). */
export async function loadSchoolThemes(loggedIn: boolean): Promise<UiThemes> {
  if (!loggedIn) return mergeUiThemes();
  const { data } = await api.get<{ ui_themes?: Partial<UiThemes> }>("/school");
  return mergeUiThemes(data.ui_themes);
}

const SAVE_HINT =
  "Themes could not be saved. Run .\\start-backend.ps1 (API on port 8001), restart npm run dev, then try again.";

/** Save portal themes for all roles. */
export async function saveSchoolThemes(payload: UiThemes): Promise<UiThemes> {
  try {
    const { data } = await api.put<{ ui_themes: UiThemes }>("/school/themes", payload);
    return mergeUiThemes(data.ui_themes);
  } catch (e) {
    if (!(e instanceof AxiosError) || e.response?.status !== 404) {
      if (e instanceof Error && e.message === SAVE_HINT) throw e;
      throw e;
    }
    try {
      const { data } = await api.put<{ ui_themes?: Partial<UiThemes> }>("/school", { ui_themes: payload });
      if (data.ui_themes) return mergeUiThemes(data.ui_themes);
    } catch {
      /* fall through */
    }
    throw new Error(SAVE_HINT);
  }
}