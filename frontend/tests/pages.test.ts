import { expect, test } from "vite-plus/test";
import { navigationGroups, normalizePathname, resolvePage } from "@/lib/pages";

test.each([
  ["", "/"],
  ["/", "/"],
  ["////", "/"],
  ["/members", "/members"],
  ["/members///", "/members"],
  ["/members/former///", "/members/former"],
  ["/tools/api-example///", "/tools/api-example"],
  ["/members//former", "/members//former"],
])("normalizePathname(%j) returns %j", (pathname, expected) => {
  expect(normalizePathname(pathname)).toBe(expected);
});

test("normalization handles long paths without stripping interior slashes", () => {
  const pathname = `/missing/${"/".repeat(100_000)}route`;
  expect(normalizePathname(pathname)).toBe(pathname);
  expect(normalizePathname(`${pathname}${"/".repeat(100_000)}`)).toBe(pathname);
});

test("all twelve planned destinations retain unique paths and their group metadata", () => {
  const pages = navigationGroups.flatMap((group) => group.pages);
  expect(pages).toHaveLength(12);
  expect(new Set(pages.map((page) => page.path)).size).toBe(12);
  for (const group of navigationGroups) {
    for (const page of group.pages) {
      expect(resolvePage(`${page.path}///`)).toEqual({
        ...page,
        group: group.title,
        groupId: group.id,
      });
    }
  }
  expect(resolvePage("////")?.path).toBe("/members");
  expect(resolvePage("/members//former")).toBeNull();
});
