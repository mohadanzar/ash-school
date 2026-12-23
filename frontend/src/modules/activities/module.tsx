import { Dumbbell, Medal, Star, Trophy } from "lucide-react";
import type { AppModule } from "../types";
import Events from "./Events";
import EventDetail from "./EventDetail";
import Achievements from "./Achievements";
import Talent from "./Talent";
import Sports from "./Sports";

const mod: AppModule = {
  routes: [
    { path: "/events", element: <Events /> },
    { path: "/events/:id", element: <EventDetail /> },
    { path: "/achievements", element: <Achievements /> },
    { path: "/talent", element: <Talent /> },
    { path: "/sports", element: <Sports /> },
  ],
  nav: [
    { label: "Sports & events", to: "/events", icon: Trophy, order: 55, permission: "activities:read" },
    { label: "Achievements", to: "/achievements", icon: Medal, order: 56, permission: "activities:read" },
    { label: "Sports talent", to: "/talent", icon: Star, order: 57, personas: ["admin", "teacher"], permission: "activities:read" },
    { label: "Sports catalogue", to: "/sports", icon: Dumbbell, order: 58, personas: ["admin"], permission: "activities:manage" },
  ],
};
export default mod;
