import { Bell, CalendarDays, CalendarPlus, Megaphone, MessageSquare } from "lucide-react";
import type { AppModule } from "../types";
import Announcements from "./Announcements";
import Messages from "./Messages";
import CalendarPage from "./Calendar";
import Notifications from "./Notifications";
import HolidaysEvents from "./HolidaysEvents";

const mod: AppModule = {
  routes: [
    { path: "/announcements", element: <Announcements /> },
    { path: "/messages", element: <Messages /> },
    { path: "/calendar", element: <CalendarPage /> },
    { path: "/notifications", element: <Notifications /> },
    { path: "/calendar/manage", element: <HolidaysEvents /> },
  ],
  nav: [
    { label: "Announcements", to: "/announcements", icon: Megaphone, order: 50, permission: "announcements:read" },
    { label: "Messages", to: "/messages", icon: MessageSquare, order: 51, personas: ["teacher", "parent"], permission: "messages:use" },
    { label: "Calendar", to: "/calendar", icon: CalendarDays, order: 52 },
    { label: "Holidays & events", to: "/calendar/manage", icon: CalendarPlus, order: 54, personas: ["admin"], permission: "calendar:manage" },
  ],
};
export default mod;
