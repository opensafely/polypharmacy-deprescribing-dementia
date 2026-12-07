from ehrql.tables.tpp import patients, clinical_events, addresses, ethnicity_from_sus, medications, apcs
from ehrql import days, case, when, minimum_of
from codelists import *
from functools import reduce
import operator


## This function counts the frequency of gaps between prescriptions within specified time intervals
## codelist: list of codes to search for
## start_date: date to start searching from
## end_date: date to stop searching
## limit: number of prescription dates to consider
## dataset: dataset to add the columns to
def get_prescription_gaps(dataset, start_date, end_date ,codelist, column_suffix, limit):
    prev_date = start_date
    counts = {}

    base_rx = (
        medications.where(medications.dmd_code.is_in(codelist))
        .where(medications.date.is_after(start_date))
        .where(medications.date.is_on_or_before(end_date + days(365)))
        .sort_by(medications.date)
    )

    for i in range (limit):
        presc_date = (base_rx
        .where(base_rx.date.is_after(prev_date))
        .where(base_rx.date.is_not_null())
        .first_for_patient()
        .date)

        # Don't calculate gap from start date to first prescription
        if i>0:
            diff_days = (presc_date - prev_date).days

            gap_in_period = prev_date.is_on_or_before(end_date)

            # Gap length bins in days 
            gap_bins = {
                "0_14":     diff_days < 14,
                "14_30":    (diff_days >= 14) & (diff_days < 30),
                "30_60":    (diff_days >= 30) & (diff_days < 60),
                "60_90":    (diff_days >= 60) & (diff_days < 90),
                "90_180":   (diff_days >= 90) & (diff_days < 180),
                "180_365":  (diff_days >= 180) & (diff_days < 365),
                "365_plus": diff_days >= 365,
            }

            # Count the gap in its bin, if it starts within the period
            for bin_name, bin_condition in gap_bins.items():
                counts[bin_name] = counts.get(bin_name, 0) + when(gap_in_period & bin_condition).then(1).otherwise(0)
        prev_date = presc_date

    for bin_name, count in counts.items():
        dataset.add_column(f"out_num_gap_{bin_name}_{column_suffix}", count)

## Helper function to get the last matching clinical event before a given date
def last_matching_event_clinical_snomed_before(codelist, start_date, where=True):
    return(
        clinical_events.where(where)
        .where(clinical_events.snomedct_code.is_in(codelist))
        .where(clinical_events.date.is_before(start_date))
        .sort_by(clinical_events.date)
        .last_for_patient()
    )

## Helper function to get the first matching clinical event on or before a given date
def first_matching_event_clinical_snomed_on_or_before(codelist, end_date, where=True):
    return(
        clinical_events.where(where)
        .where(clinical_events.snomedct_code.is_in(codelist))
        .where(clinical_events.date.is_on_or_before(end_date))
        .sort_by(clinical_events.date)
        .first_for_patient()
    )

## Helper function to get the last matching APC admission before a given date
def last_matching_event_apc_before(codelist, start_date, only_prim_diagnoses=False, where=True):
    query = apcs.where(where).where(apcs.admission_date.is_before(start_date))
    if only_prim_diagnoses:
        query = query.where(
            apcs.primary_diagnosis.is_in(codelist)
        )
    else:
        query = query.where(apcs.all_diagnoses.contains_any_of(codelist))
    return query.sort_by(apcs.admission_date).last_for_patient()

## Helper function to get most recent matching clinical event before a given date 
def last_matching_event_clinical_ctv3_before(codelist, start_date, where=True):
    return(
        clinical_events.where(where)
        .where(clinical_events.ctv3_code.is_in(codelist))
        .where(clinical_events.date.is_before(start_date))
        .sort_by(clinical_events.date)
        .last_for_patient()
    )

## Helper function to get any matching clinical event before a given date
def ever_matching_event_clinical_ctv3_before(codelist, start_date, where=True):
    return(
        clinical_events.where(where)
        .where(clinical_events.ctv3_code.is_in(codelist))
        .where(clinical_events.date.is_before(start_date))
    )

## Helper function to get any matching clinical event (SNOMED) before a given date
def ever_matching_event_clinical_snomed_before(codelist, start_date, where=True):
    return(
        clinical_events.where(where)
        .where(clinical_events.snomedct_code.is_in(codelist))
        .where(clinical_events.date.is_before(start_date))
    )

## Helper function to get any matching medication (dm+d) before a given date
def ever_matching_med_dmd_before(codelist, start_date, where=True):
    return(
        medications.where(where)
        .where(medications.dmd_code.is_in(codelist))
        .where(medications.date.is_before(start_date))
    )

## Whether a patient is taking a medication on index_date, from prescriptions in the lookback days before it:
## at least min_prescriptions, first to last at least min_span days apart, last within index_gap days of index_date
def takes_medication_on(codelist, index_date, index_gap, min_prescriptions, min_span, lookback=365):
    rx = (
        medications.where(medications.dmd_code.is_in(codelist))
        .where(medications.date.is_on_or_after(index_date - days(lookback)))
        .where(medications.date.is_before(index_date))
    )
    first_rx_date = rx.sort_by(rx.date).first_for_patient().date
    last_rx_date = rx.sort_by(rx.date).last_for_patient().date
    return (
        (rx.count_for_patient() >= min_prescriptions) &
        ((last_rx_date - first_rx_date).days >= min_span) &
        last_rx_date.is_on_or_after(index_date - days(index_gap))
    )

# filter a codelist based on whether its values included a specified set of allowed values (include)
def filter_codes_by_category(codelist, include):
    return {k:v for k,v in codelist.items() if v in include}


## Not currently used in the pipeline. Kept for the planned sensitivity analyses that define stopping
## relative to a medication review (see the commented-out call in dataset_definition_desc.py).
## this function identifies the first date within a time period on which a patient "stops" a medication following a specified clinical event.
## A stop is defined at an event where the patient was on the medication beforehand (a prescription within `lookback` days before the event)
## and the gap between the last prescription before the event and the next prescription on/after the event is at least gap_size days
## (or there is no later prescription). The clinical event is considered as the trigger for identifying stopping events,
## so the this date is treated as the date of stopping.
## Inputs:
## dataset - the ehrQL dataset which the variables will be added to
## start_date - the start date for the time period
## end_date - the end date of the time period
## med_codelist - the codelist for the medication for which stopping is being identified
## event_codelist - the codelist for the clinical event after which stopping is being identified
## column_name - the name of the column to add for the stopping date
## limit - the maximum number of clinical events to consider when identifying stopping events, starting from the first event after the start date
## gap_size - the number of days between prescriptions to define a stopping event
## lookback - the number of days before the event in which a prescription must exist for the patient to count as being on the medication
def get_stopping_dates_after_event(dataset, start_date, end_date ,med_codelist, event_codelist, column_name, limit, gap_size, lookback=365):

    #filter medications table to just prescriptions of interest within the date range (including the lookback before the start date), sorted by date
    base_rx = (
        medications.where(medications.dmd_code.is_in(med_codelist))
        .where(medications.date.is_on_or_after(start_date - days(lookback)))
        .where(medications.date.is_on_or_before(end_date + days(gap_size)))
        .sort_by(medications.date)
    )

    #filter events to those of interest within the date range, sorted by date
    events = (
    clinical_events
    .where(clinical_events.snomedct_code.is_in(event_codelist))
    .where(clinical_events.date.is_on_or_between(start_date, end_date))
    .sort_by(clinical_events.date)
    )

    stop_dates = []
    prev_event_date = None

    #This loop cycle through events in the date range and checks if an event falls within a period greater than n days without a prescription, which we classify as a stopping event.
    for i in range(limit):

        # next event (the first iteration includes events on the start date itself)
        if prev_event_date is None:
            event_date = events.first_for_patient().date
        else:
            event_date = (
                events
                .where(events.date.is_after(prev_event_date))
                .first_for_patient()
                .date)

        # last prescription before event (shows the patient was on the medication)
        last_rx_before_event = (
            base_rx
            .where(base_rx.date.is_before(event_date))
            .last_for_patient()
            .date
        )

        # first prescription on or after event
        first_rx_after_event = (
            base_rx
            .where(base_rx.date.is_on_or_after(event_date))
            .first_for_patient()
            .date
        )

        # patient was on the medication: a prescription within the lookback window before the event
        on_med_before_event = (
            last_rx_before_event.is_not_null() &
            last_rx_before_event.is_on_or_after(event_date - days(lookback))
        )

        # calculate gap between the prescriptions either side of the event
        diff_days = (first_rx_after_event - last_rx_before_event).days

        # check if the gap spanning the event is larger than the specified size
        # (no later prescription up to end_date + gap_size also means the gap is at least gap_size)
        stop_date = when((event_date.is_not_null()) & on_med_before_event &
            ((diff_days >= gap_size) | (first_rx_after_event.is_null()))
            ).then(event_date).otherwise(None)

        stop_dates = stop_dates + [stop_date]
        prev_event_date = event_date

    first_stop_after_event = minimum_of(*stop_dates)

    dataset.add_column(
        f"{column_name}",
        first_stop_after_event
    )

## This function identifies the first date within a time period on which a patient "stops" a medication, based only on gaps between prescriptions.
## Starting from the last prescription before start_date, it steps through consecutive prescriptions.
## The first gap of at least gap_size days (or no further prescription) is a stop,
## and the stop date is the last prescription before the gap plus gap_size (the date the gap is confirmed).
## Only stop dates between start_date and end_date are counted, for patients taking the medication on start_date
## (takes_medication_on() with index_gap = gap_size).
## One column is added per gap size, named f"{column_prefix}_{gap_size}".
## Inputs:
## dataset - the ehrQL dataset which the variables will be added to
## start_date - the start date for the time period
## end_date - the end date of the time period
## med_codelist - the codelist for the medication for which stopping is being identified
## column_prefix - the start of the column names (e.g. "out_dat_stop_acei")
## limit - the maximum number of prescriptions to step through (should exceed the number of prescriptions a patient gets in the period)
## gap_sizes - list of gap sizes (days without a prescription) that define a stop
## lookback - the number of days before start_date in which prescriptions are counted
## min_prescriptions, min_span - passed to takes_medication_on()
def get_stopping_dates(dataset, start_date, end_date, med_codelist, column_prefix, limit, gap_sizes, lookback=365, min_prescriptions=1, min_span=0):

    #filter medications table to just prescriptions of interest within the date range (including the lookback before the start date
    #and the largest gap after the end date, so gaps starting near the end of the period can be confirmed), sorted by date
    base_rx = (
        medications.where(medications.dmd_code.is_in(med_codelist))
        .where(medications.date.is_on_or_after(start_date - days(lookback)))
        .where(medications.date.is_on_or_before(end_date + days(max(gap_sizes))))
        .sort_by(medications.date)
    )

    # last prescription before the start date (null if the patient is not on the medication)
    prev_rx_date = (
        base_rx
        .where(base_rx.date.is_before(start_date))
        .last_for_patient()
        .date
    )

    on_at_start = {
        gap_size: takes_medication_on(med_codelist, start_date, gap_size, min_prescriptions, min_span, lookback)
        for gap_size in gap_sizes
    }

    stop_dates = {gap_size: [] for gap_size in gap_sizes}

    #This loop steps through consecutive prescriptions and checks the gap to the next one for each gap size.
    #The prescription queries are shared across gap sizes.
    for i in range(limit):

        # next prescription after the previous one (null if there are no more in the window)
        next_rx_date = (
            base_rx
            .where(base_rx.date.is_after(prev_rx_date))
            .first_for_patient()
            .date
        )

        diff_days = (next_rx_date - prev_rx_date).days

        for gap_size in gap_sizes:
            # stop is confirmed gap_size days after the last prescription before the gap
            stop_date = prev_rx_date + days(gap_size)

            # a stop if the gap is at least gap_size (or no later prescription), and the stop date is in the period
            stop_dates[gap_size].append(
                when(on_at_start[gap_size] &
                    (prev_rx_date.is_not_null()) &
                    ((diff_days >= gap_size) | (next_rx_date.is_null())) &
                    (stop_date.is_on_or_between(start_date, end_date))
                ).then(stop_date).otherwise(None)
            )

        prev_rx_date = next_rx_date

    # first stop in the period for each gap size
    for gap_size in gap_sizes:
        dataset.add_column(
            f"{column_prefix}_{gap_size}",
            minimum_of(*stop_dates[gap_size])
        )

def get_latest_ethnicity(
        index_date, codelist, grouping=6
    ):
        latest_ethnicity_from_codes_category_num = (
            clinical_events.where(clinical_events.snomedct_code.is_in(codelist))
            .where(clinical_events.date.is_on_or_before(index_date))
            .sort_by(clinical_events.date)
            .last_for_patient()
            .snomedct_code.to_category(codelist)
        )

        if grouping == 6:
            latest_ethnicity_from_codes = case(
                when(latest_ethnicity_from_codes_category_num == "1").then("White"),
                when(latest_ethnicity_from_codes_category_num == "2").then("Mixed"),
                when(latest_ethnicity_from_codes_category_num == "3").then("Asian"), # Asian or Asian British
                when(latest_ethnicity_from_codes_category_num == "4").then("Black"), # Black or Black British
                when(latest_ethnicity_from_codes_category_num == "5").then("Other"), # Chinese or Other Ethnic group
            )

            ethnicity_sus = case(
                when(ethnicity_from_sus.code.is_in(["A", "B", "C"])).then("White"),
                when(ethnicity_from_sus.code.is_in(["D", "E", "F", "G"])).then("Mixed"),
                when(ethnicity_from_sus.code.is_in(["H", "J", "K", "L"])).then("Asian"),
                when(ethnicity_from_sus.code.is_in(["M", "N", "P"])).then("Black"),
                when(ethnicity_from_sus.code.is_in(["R", "S"])).then("Other"),
            )
        elif grouping == 16:
            latest_ethnicity_from_codes = case(
                when(latest_ethnicity_from_codes_category_num == "1").then("White British"),
                when(latest_ethnicity_from_codes_category_num == "2").then("White Irish"),
                when(latest_ethnicity_from_codes_category_num == "3").then("Other White"),
                when(latest_ethnicity_from_codes_category_num == "4").then("White and Caribbean"),
                when(latest_ethnicity_from_codes_category_num == "5").then("White and African"),
                when(latest_ethnicity_from_codes_category_num == "6").then("White and Asian"),
                when(latest_ethnicity_from_codes_category_num == "7").then("Other Mixed"),
                when(latest_ethnicity_from_codes_category_num == "8").then("Indian"),
                when(latest_ethnicity_from_codes_category_num == "9").then("Pakistani"),
                when(latest_ethnicity_from_codes_category_num == "10").then("Bangladeshi"),
                when(latest_ethnicity_from_codes_category_num == "11").then("Other Asian"),
                when(latest_ethnicity_from_codes_category_num == "12").then("Caribbean"),
                when(latest_ethnicity_from_codes_category_num == "13").then("African"),
                when(latest_ethnicity_from_codes_category_num == "14").then("Other Black"),
                when(latest_ethnicity_from_codes_category_num == "15").then("Chinese"),
                when(latest_ethnicity_from_codes_category_num == "16").then("All other ethnic groups"),
            )

            ethnicity_sus = case(
                when(ethnicity_from_sus.code == "A").then("White British"),
                when(ethnicity_from_sus.code == "B").then("White Irish"),
                when(ethnicity_from_sus.code == "C").then("Other White"),
                when(ethnicity_from_sus.code == "D").then("White and Caribbean"),
                when(ethnicity_from_sus.code == "E").then("White and African"),
                when(ethnicity_from_sus.code == "F").then("White and Asian"),
                when(ethnicity_from_sus.code == "G").then("Other Mixed"),
                when(ethnicity_from_sus.code == "H").then("Indian"),
                when(ethnicity_from_sus.code == "J").then("Pakistani"),
                when(ethnicity_from_sus.code == "K").then("Bangladeshi"),
                when(ethnicity_from_sus.code == "L").then("Other Asian"),
                when(ethnicity_from_sus.code == "M").then("Caribbean"),
                when(ethnicity_from_sus.code == "N").then("African"),
                when(ethnicity_from_sus.code == "P").then("Other Black"),
                when(ethnicity_from_sus.code == "R").then("Chinese"),
                when(ethnicity_from_sus.code == "S").then("All other ethnic groups"),
            )

        ethnicity_combined = case(
            when(latest_ethnicity_from_codes.is_not_null()).then(
                latest_ethnicity_from_codes
            ),
            when(
                latest_ethnicity_from_codes.is_null() & ethnicity_sus.is_not_null()
            ).then(ethnicity_sus),
            otherwise="Missing",
        )

        return ethnicity_combined

def get_imd(index_date, groups=5, max_imd=32844):
    step = max_imd / groups
    whens = []

    imd = addresses.for_patient_on(index_date).imd_rounded

    for i in range(groups):
        lower = int(step * i)
        upper = int(step * (i + 1))

        if i == 0:
            label = "1 (most deprived)"
        elif i == groups - 1:
            label = f"{groups} (least deprived)"
        else:
            label = str(i + 1)

        condition = (imd >= lower) & (imd < upper)
        whens.append(when(condition).then(label))

    imd_grouped=case(
        *whens,
        otherwise="unknown",
    )

    return imd_grouped


def check_date_validity(
    date_to_check,
    death_date,
    check_not_before_dob=True,
    check_not_after_death=True
):

    conditions = []

    ## Base requirement: must not be null
    conditions.append(date_to_check.is_not_null())

    ## Check not before DOB
    if check_not_before_dob:
        conditions.append(
            patients.date_of_birth.is_null()
            | (date_to_check >= patients.date_of_birth)
        )

    ## Check not after death
    if check_not_after_death:
        conditions.append(
            death_date.is_null()
            | (date_to_check <= death_date)
        )

    ## Combine all validity conditions
    is_valid = conditions[0]
    for cond in conditions[1:]:
        is_valid = is_valid & cond

    return case(
        when(is_valid).then(date_to_check),
        otherwise=None
    )

def any_of(conditions):
    return reduce(operator.or_, conditions)

def has_condition_before(
    index_date,
    death_date,
    snomed=None,
    dmd1=None,
    dmd2=None,
    where=True,
):
    conditions = []

    if snomed is not None:
        filtered = ever_matching_event_clinical_snomed_before(
            snomed,
            index_date,
            where=where,
        )

        conditions.append(
            filtered.where(
                check_date_validity(
                    filtered.date,
                    death_date=death_date,
                ).is_not_null()
            ).exists_for_patient()
        )

    for dmd in [dmd1, dmd2]:
        if dmd is not None:
            filtered = ever_matching_med_dmd_before(
                dmd,
                index_date,
                where=where,
            )

            conditions.append(
                filtered.where(
                    check_date_validity(
                        filtered.date,
                        death_date=death_date,
                    ).is_not_null()
                ).exists_for_patient()
            )

    if not conditions:
        raise ValueError(
            "Must provide at least one SNOMED or DMD codelist."
        )

    return any_of(conditions)

## This code is borrowed from Zoe Zou at https://github.com/opensafely/cambridge-multimorbidity-score/tree/Codelists-for-CMS
## It calculates the cambridge mulimorbidity score for a patient based on their clinical events and medications, using the specified index date.
## It can return either the total score or the individual components of the score.
def get_cms_on_date(index_date, death_date, return_components=False):

    cms = clinical_events.exists_for_patient().as_int().as_float() * 0
    components = {}

    for name, weight, snomed, dmd1, dmd2 in [
        ("alcohol",      0.65, multimorbidity_dict["MS_AlcoholProblem_snomed"], None, None),
        ("anxiety",      0.50, multimorbidity_dict["MS_AnxietyDepression_snomed"], multimorbidity_dict["MS_AnxietyDepression_dmd"], None),
        ("asthma",       0.19, multimorbidity_dict["MS_Asthma_snomed"], multimorbidity_dict["MS_Asthma_dmd"], None),
        ("af",           1.34, multimorbidity_dict["MS_AF_snomed"], None, None),
        ("cancer",       1.53, multimorbidity_dict["MS_Cancer_snomed"], None, None),
        ("ckd",          0.53, multimorbidity_dict["MS_CKD_snomed"], None, None),
        ("constipation", 1.12, None, multimorbidity_dict["MS_Constipation_dmd"], None),
        ("copd",         1.46, multimorbidity_dict["MS_COPD_snomed"], None, None),
        ("ctd",          0.43, multimorbidity_dict["MS_CTD_snomed"], None, None),
        ("chd",          0.49, multimorbidity_dict["MS_CHD_snomed"], None, None),
        ("dementia",     2.50, multimorbidity_dict["MS_Dementia_snomed"], None, None),
        ("diabetes",     0.75, multimorbidity_dict["MS_Diabetes_snomed"], None, None),
        ("epilepsy",     0.92, multimorbidity_dict["MS_Epilepsy_snomed"], multimorbidity_dict["MS_Epilepsy_dmd"], None),
        ("hearing_loss", 0.09, multimorbidity_dict["MS_HL_snomed"], None, None),
        ("hf",           1.18, multimorbidity_dict["MS_HF_snomed"], None, None),
        ("hypertension", 0.08, multimorbidity_dict["MS_Hypertension_snomed"], None, None),
        ("ibs",          0.21, multimorbidity_dict["MS_IBS_snomed"], multimorbidity_dict["MS_IBS_dmd"], None),
        ("psychosis",    0.64, multimorbidity_dict["MS_Psychosis_snomed"], multimorbidity_dict["MS_Psychosis_dmd"], None),
        ("stroke",       0.80, multimorbidity_dict["MS_StrokeTIA_snomed"], None, None),
        ("pain",         0.92, None,
                        multimorbidity_dict["MS_PC_Analgesics_dmd"],
                        multimorbidity_dict["MS_PC_Antiepileptic_dmd"]),
    ]:

        binary = has_condition_before(
            index_date=index_date,
            death_date=death_date,
            snomed=snomed,
            dmd1=dmd1,
            dmd2=dmd2,
        ).as_int()

        cms += binary.as_float() * weight

        if return_components:
            components[name] = binary

    if return_components:
        components["cms"] = cms
        return components

    return cms
