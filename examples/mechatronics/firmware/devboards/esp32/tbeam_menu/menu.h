// A small menu: a tree of const tables and the state that walks through it. No Arduino in here, so that it can be
// compiled and tested on a PC; the sketch draws it and gives it the keys.
#pragma once
#include <stdint.h>

enum class Key : uint8_t { None, Up, Down, Back, Enter };

struct Menu;

// One line of a menu. Exactly one of sub, action and value is set.
struct Item {
  const char *label;
  const Menu *sub;           // opens another menu
  void (*action)();          // does something
  int *value;                // a number to edit, from low to high
  int low, high, step;
  void (*changed)(int);      // told each new value while it is edited (may be null)
};

struct Menu {
  const char *title;
  const Item *items;
  uint8_t count;
};

constexpr Item submenu(const char *label, const Menu *menu) { return {label, menu, nullptr, nullptr, 0, 0, 0, nullptr}; }
constexpr Item command(const char *label, void (*action)()) { return {label, nullptr, action, nullptr, 0, 0, 0, nullptr}; }
constexpr Item number(const char *label, int *value, int low, int high, int step, void (*changed)(int) = nullptr)
{
  return {label, nullptr, nullptr, value, low, high, step, changed};
}

class MenuWalker {
public:
  static const uint8_t DEPTH = 6;     // menus inside each other
  static const uint8_t ROWS = 4;      // lines under the title that the screen has room for

  explicit MenuWalker(const Menu *root) { path[0] = {root, 0, 0}; }

  const Menu &menu() const { return *path[level].menu; }
  const Item &item() const { return menu().items[path[level].cursor]; }
  uint8_t cursor() const { return path[level].cursor; }
  uint8_t top() const { return path[level].top; }        // the first line on the screen
  uint8_t depth() const { return level; }
  bool editing() const { return edit; }

  // Returns true when the screen has to be drawn again.
  bool press(Key key)
  {
    if (key == Key::None)
      return false;
    return edit ? pressEditing(key) : pressWalking(key);
  }

private:
  struct Place { const Menu *menu; uint8_t cursor, top; };

  bool pressWalking(Key key)
  {
    Place &at = path[level];
    switch (key) {
    case Key::Up:
      at.cursor = at.cursor ? at.cursor - 1 : at.menu->count - 1;     // around the ends
      break;
    case Key::Down:
      at.cursor = at.cursor + 1 < at.menu->count ? at.cursor + 1 : 0;
      break;
    case Key::Back:
      if (!level)
        return false;
      level--;                                                        // the cursor is where it was
      return true;
    case Key::Enter:
      if (item().sub) {
        if (level + 1 >= DEPTH)
          return false;
        const Menu *next = item().sub;
        path[++level] = {next, 0, 0};
      } else if (item().value) {
        before = *item().value;
        edit = true;
      } else if (item().action) {
        item().action();
      }
      return true;
    default:
      return false;
    }
    if (at.cursor < at.top)
      at.top = at.cursor;
    if (at.cursor >= at.top + ROWS)
      at.top = at.cursor - ROWS + 1;
    return true;
  }

  bool pressEditing(Key key)
  {
    const Item &it = item();
    int value = *it.value;
    switch (key) {
    case Key::Up:    value += it.step; break;
    case Key::Down:  value -= it.step; break;
    case Key::Back:  value = before; edit = false; break;             // forget the change
    case Key::Enter: edit = false; return true;                       // keep it
    default: return false;
    }
    if (value < it.low) value = it.low;
    if (value > it.high) value = it.high;
    if (value != *it.value) {
      *it.value = value;
      if (it.changed)
        it.changed(value);
    }
    return true;
  }

  Place path[DEPTH];
  uint8_t level = 0;
  bool edit = false;
  int before = 0;
};
