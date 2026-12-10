# UC-7 review and moderation verification

Requirement 7 of the professor's original `proj_spec.docx` governs this implementation.

| Requirement | Implementation and verification |
|---|---|
| Any user can rate or comment on any book | Visitors, registered customers (RCs), VIP customers (VCs), and staff (SUs) can submit reviews on any existing book. A rating must be a whole number from 1 to 5. Visitor reviews have a null account ID. Each blocked comment gets a warning in the response. Signed-in authors also have a saved warning count. |
| Purchasers receive higher weight | A completed purchase of the reviewed book gives the rating weight 2. Other ratings have weight 1. The professor leaves the factor open, so the implementation uses Report 2's weights. Each valid rating counts once toward the minimum. |
| More than three ratings are required for either order list | With four or more valid ratings, an unrounded weighted average below 2 puts the book on the no-order list, and an average above 4 puts it on the to-order list. Exactly 2 or 4 stays normal. Staff can see both lists in Inventory, and the cart and checkout reject no-order books. Purchases and startup refresh saved ratings and flags. |
| Staff maintain the taboo list, and matches are censored or blocked | One to three matches are masked with asterisks. Four or more matches block the entire comment and earn exactly one warning. Matching ignores case and respects word boundaries. Repetitions count separately, and overlapping phrases use the longest match at the same starting position. |
| More than two warnings suspend an RC or demote a VC | Only blocked comments earn warnings. An RC is suspended on the third warning. A VC becomes an active RC on the third warning and is subject to RC suspension on a later blocked comment, so a demoted VC keeps all three warnings and never goes through reinstatement. A suspended account cannot sign in, and an account that is signed in when it is suspended is signed out. When staff reinstate an account with warnings, they must choose to remove 1 or 2 of them, and the count never goes below 0. Removing 1 leaves a customer with three warnings one blocked comment from another suspension; removing 2 leaves them two. The activity log records how many were removed. The first startup on a legacy store rebuilds account warning counts from saved blocked comments and records that the conversion ran. |

## Differences from the reports and open interpretations

Report 1 UC-7 describes a warning followed by repeated-offense suspension and demotion. Report 2 §4.3 counts every taboo-bearing comment as an offense and suspends on offense two. Requirement 7 ties the warning to a blocked comment and sets the RC threshold above two warnings. The VC demotion clause gives no separate threshold. This implementation applies the same threshold and chooses the consequence based on the author's role when the warning is issued.

Requirement 7 blocks the comment entirely and leaves accompanying stars unspecified. The implementation retains valid stars under Report 2's UC-7 design and excludes the blocked text from the public review list. The brief also leaves repeated ratings, whether stars and comments must be submitted together, and VIP requalification after demotion unspecified. Existing behavior permits repeated and separate submissions and uses requirement 8's ordinary promotion rules.

The one-time conversion preserves review records, account roles, suspension status, and balances. A legacy warning without a saved blocked comment cannot be reconstructed. Account status and roles assigned by older versions may require staff review. Startup continues to refresh the derived book ratings and order flags.

## Verification

Run `python -m pytest -q` in the project's virtual environment and `git diff --check`. The Flask route tests confirm that a new visitor session can read an anonymous review after restart, that blocked text stays hidden, and that visitor warnings appear only in the submission response and leave account records unchanged. The business tests also cover rating thresholds, purchase weights, the staff order lists, taboo-word boundaries, retained stars, account warning counts, RC suspension, VC demotion, and startup migration.

## Outside UC-7

Requirement 6 is handled separately from review moderation. A negative balance blocks sign-in until staff record a deposit that leaves a positive balance and reopen the account. Requirement 4 describes staff finance answers, which the current assistant does not provide.
