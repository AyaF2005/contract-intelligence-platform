"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  FileText,
  LayoutGrid,
  LifeBuoy,
  LogOut,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  UploadCloud,
} from "lucide-react";

import {
  APP_TAGLINE,
} from "@/lib/site-config";

const navItems = [
  {
    label: "Dashboard",
    href: "/",
    icon: LayoutGrid,
  },
  {
    label: "Upload",
    href: "/upload",
    icon: UploadCloud,
  },
  {
    label: "Contracts",
    href: "/contracts",
    icon: FileText,
  },
];

const COLLAPSED_KEY = "nav.collapsed";

export function AppSidebar() {
  const pathname = usePathname();
  const [collapsed, setCollapsed] = useState(false);

  // read after mount so the server and the first client render agree
  useEffect(() => {
    try {
      setCollapsed(window.localStorage.getItem(COLLAPSED_KEY) === "true");
    } catch {
      // a browser refusing storage just starts expanded
    }
  }, []);

  function toggle() {
    setCollapsed((wasCollapsed) => {
      const next = !wasCollapsed;
      try {
        window.localStorage.setItem(COLLAPSED_KEY, String(next));
      } catch {
        // the toggle still works, it is only the memory of it that is lost
      }
      return next;
    });
  }

  return (
    <aside
      className={`flex h-full shrink-0 flex-col rounded-2xl border border-neutral-200 bg-gradient-to-b from-primary-50/70 via-white to-white shadow-sm transition-[width] duration-200 ${
        collapsed ? "w-16" : "w-64"
      }`}
    >
      <div
        className={`flex items-start gap-2 py-6 ${
          collapsed ? "px-3" : "px-6"
        }`}
      >
        {!collapsed && (
          <div className="min-w-0 flex-1">
            <h1 className="truncate text-xl font-bold tracking-tight text-brand">
              Contract{" "}
              <span className="bg-gradient-to-r from-primary-600 to-primary-400 bg-clip-text text-transparent">
                AI
              </span>
            </h1>
            <p className="mt-1 truncate text-xs text-neutral-500">
              {APP_TAGLINE}
            </p>
          </div>
        )}

        <button
          type="button"
          onClick={toggle}
          title={collapsed ? "Expand the menu" : "Collapse the menu"}
          aria-label={collapsed ? "Expand the menu" : "Collapse the menu"}
          aria-pressed={collapsed}
          className={`rounded-lg p-2 text-neutral-500 transition-colors hover:bg-neutral-100 hover:text-neutral-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary-400 ${
            collapsed ? "mx-auto" : ""
          }`}
        >
          {collapsed ? (
            <PanelLeftOpen
              className="h-[18px] w-[18px]"
              aria-hidden="true"
            />
          ) : (
            <PanelLeftClose
              className="h-[18px] w-[18px]"
              aria-hidden="true"
            />
          )}
        </button>
      </div>

      <nav className="flex flex-col gap-1 px-3" aria-label="Primary">
        {navItems.map(({ label, href, icon: Icon }) => {
          const isActive =
            href === "/"
              ? pathname === "/"
              : pathname.startsWith(href);

          return (
            <Link
              key={label}
              href={href}
              aria-current={isActive ? "page" : undefined}
              title={collapsed ? label : undefined}
              className={`flex items-center gap-3 rounded-lg py-2.5 text-sm font-medium transition-colors ${
                collapsed ? "justify-center px-2" : "px-3"
              } ${
                isActive
                  ? "bg-primary-50 text-primary-700"
                  : "text-neutral-600 hover:bg-neutral-100 hover:text-neutral-900"
              }`}
            >
              <Icon
                className="h-[18px] w-[18px] shrink-0"
                aria-hidden="true"
              />
              {!collapsed && label}
            </Link>
          );
        })}
      </nav>

      <div className="mt-auto flex flex-col gap-1 px-3 pb-6">
        <Link
          href="/upload"
          title={collapsed ? "New Analysis" : undefined}
          className={`mb-4 flex items-center justify-center gap-2 rounded-lg bg-primary-600 py-2.5 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-primary-700 ${
            collapsed ? "px-2" : "px-4"
          }`}
        >
          <Plus className="h-4 w-4 shrink-0" aria-hidden="true" />
          {!collapsed && "New Analysis"}
        </Link>

        <a
          href="#"
          title={collapsed ? "Support" : undefined}
          className={`flex items-center gap-3 rounded-lg py-2.5 text-sm font-medium text-neutral-600 transition-colors hover:bg-neutral-100 hover:text-neutral-900 ${
            collapsed ? "justify-center px-2" : "px-3"
          }`}
        >
          <LifeBuoy
            className="h-[18px] w-[18px] shrink-0"
            aria-hidden="true"
          />
          {!collapsed && "Support"}
        </a>

        <a
          href="#"
          title={collapsed ? "Sign Out" : undefined}
          className={`flex items-center gap-3 rounded-lg py-2.5 text-sm font-medium text-neutral-600 transition-colors hover:bg-neutral-100 hover:text-neutral-900 ${
            collapsed ? "justify-center px-2" : "px-3"
          }`}
        >
          <LogOut
            className="h-[18px] w-[18px] shrink-0"
            aria-hidden="true"
          />
          {!collapsed && "Sign Out"}
        </a>
      </div>
    </aside>
  );
}