## General

In Inventory Settings, you must have:

> - Storage Locations

## Tray types

Tray types can be configured in the Inventory settings. A tray type
defines how much cells a tray can hold. It is a square or rectangle
matrix of n cols \* m rows.

## Locations

The tray type can be configured in Stock Locations.

The tray type of a tray can be changed as long as none of its cell
contains products. When changed, it archives the cells and creates new
ones as configured on the new tray type.

Rows and columns must be positive. A tray type used by an active or archived
location cannot be resized or archived. Tray cells cannot be replaced while
stock movements still refer to them. Complete or cancel those movements first.
This includes detailed-operation and final destinations. Active routing and
putaway rules must also be updated before their cells can be replaced.
Operation-type defaults and reordering rules must not reference cells being
replaced. Stock, reservations and unapplied inventory counts must be cleared
first, including stock held in transit cells.

Cells replaced by a configuration change remain archived when the tray or an
ancestor location is restored. Their records and historical transfer links are
preserved. Generated cell coordinates are read-only in the location form.
New stock movements cannot use retired cells or their descendants. For returns
from historical cells, configure an active return destination on the operation
type. Last Used putaway skips retired history and keeps its native fallback.

The matrix widget on Tray locations can be clicked to reach a
sub-location. Blue squares represent the locations that contain goods.
Save a location and its configuration before clicking its matrix. Extra cells
and duplicate coordinates cannot be added to a generated grid. Completed
transfer corrections that would change stock in retired cells are blocked;
use an adjustment in an active location instead.
