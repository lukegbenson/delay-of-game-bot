# Score game states with nflfastR's win probability model. Called by wp.py:
#   Rscript wp.R <states.csv> <result.csv>
# Writes one vegas_wp per input row, in the same order.

if (!requireNamespace("nflfastR", quietly = TRUE) ||
      packageVersion("nflfastR") < "7.0.0") {
  stop("nflfastR 7.0.0 or newer is needed. In R, run: install.packages(\"nflfastR\")")
}

args <- commandArgs(trailingOnly = TRUE)
states <- data.table::fread(args[1], na.strings = "NA", data.table = FALSE)
result <- nflfastR::calculate_win_probability(states)
stopifnot(nrow(result) == nrow(states))
data.table::fwrite(result["vegas_wp"], args[2], na = "NA")
