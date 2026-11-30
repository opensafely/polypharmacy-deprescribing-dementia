## This function applies quality assurance checks and describes the resulting dataset.
## Uses add_flow_step() and describe_data() from analysis/utility.R

qa <- function(input, flow, suffix = "", describe = TRUE) {
  # Apply quality assurance to dataset

  # Remove records with missing patient id ----
  print("Remove records with missing patient id")
  input <- input[!is.na(input$patient_id), ]
  flow <- add_flow_step(flow, description = "Quality assurance: Removed records with missing patient id", input = input)

  current_year <- as.numeric(format(Sys.Date(), "%Y"))

  # Birth year recorded and not in the future
  input <- input[
    !is.na(input$qa_num_birth_year) &
      (as.numeric(input$qa_num_birth_year) <= current_year),
  ]
  flow <- add_flow_step(flow, description = "Quality assurance: Year of birth recorded and not in the future", input = input)

  # Year of death not in the future
  input <- input[
    is.na(input$qa_num_death_year) |
      (as.numeric(input$qa_num_death_year) <= current_year),
  ]
  flow <- add_flow_step(flow, description = "Quality assurance: Year of death not in the future", input = input)

  # Describe data ----
  if (isTRUE(describe)) {
    print("Describe qa data")
    describe_data(df = input, name = "qa", suffix = suffix)
  }
  return(list(input = input, flow = flow))
}
