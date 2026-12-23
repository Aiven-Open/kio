//! Construct `datetime.datetime` and `datetime.timedelta` via the C API.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::sync::PyOnceLock;
use pyo3::types::{PyDateTime, PyDelta, PyDeltaAccess, PyTzInfo};

const MICROSECONDS_PER_SECOND: i64 = 1_000_000;
const MICROSECONDS_PER_DAY: i64 = 86_400 * MICROSECONDS_PER_SECOND;
const MILLISECONDS_PER_DAY: i64 = 86_400_000;

fn timedelta_component_i32(value: i64, component: &str) -> PyResult<i32> {
    i32::try_from(value)
        .map_err(|_| PyValueError::new_err(format!("timedelta {component} overflow")))
}

pub(crate) fn timedelta_from_milliseconds(
    py: Python<'_>,
    milliseconds: i64,
) -> PyResult<Py<PyAny>> {
    let mut microseconds = milliseconds
        .checked_mul(1_000)
        .ok_or_else(|| PyValueError::new_err("timedelta milliseconds overflow"))?;
    let days = timedelta_component_i32(microseconds.div_euclid(MICROSECONDS_PER_DAY), "days")?;
    microseconds = microseconds.rem_euclid(MICROSECONDS_PER_DAY);
    let seconds =
        timedelta_component_i32(microseconds.div_euclid(MICROSECONDS_PER_SECOND), "seconds")?;
    microseconds = microseconds.rem_euclid(MICROSECONDS_PER_SECOND);
    let microseconds = timedelta_component_i32(microseconds, "microseconds")?;
    Ok(PyDelta::new(py, days, seconds, microseconds, true)?
        .into_any()
        .unbind())
}

/// Returns the year, month and day of the proleptic Gregorian date `days` after
/// 1970-01-01, by Howard Hinnant's `civil_from_days`:
/// <https://howardhinnant.github.io/date_algorithms.html#civil_from_days>
fn civil_from_days(days: i64) -> (i64, u8, u8) {
    // Count from 0000-03-01, such that leap days fall at the end of a year, and
    // split into 400-year eras of 146,097 days.
    let days = days + 719_468;
    let era = days.div_euclid(146_097);
    let day_of_era = days.rem_euclid(146_097);
    let leap_days = day_of_era / 1_460 - day_of_era / 36_524 + day_of_era / 146_096;
    let year_of_era = (day_of_era - leap_days) / 365;
    let days_before_year = 365 * year_of_era + year_of_era / 4 - year_of_era / 100;
    let day_of_year = day_of_era - days_before_year;
    // Months are numbered from March, as 0, to February, as 11.
    let month_from_march = (5 * day_of_year + 2) / 153;
    let day = day_of_year - (153 * month_from_march + 2) / 5 + 1;
    let month = if month_from_march < 10 {
        month_from_march + 3
    } else {
        month_from_march - 9
    };
    let year = era * 400 + year_of_era + i64::from(month <= 2);
    (year, month as u8, day as u8)
}

pub(crate) fn datetime_from_timestamp_milliseconds(
    py: Python<'_>,
    timestamp_ms: i64,
) -> PyResult<Py<PyAny>> {
    let days = timestamp_ms.div_euclid(MILLISECONDS_PER_DAY);
    let (year, month, day) = civil_from_days(days);
    let year = i32::try_from(year)
        .map_err(|_| PyValueError::new_err(format!("year {year} is out of range")))?;
    let millisecond_of_day = timestamp_ms.rem_euclid(MILLISECONDS_PER_DAY);
    let second_of_day = millisecond_of_day / 1_000;
    let utc = PyTzInfo::utc(py)?;
    Ok(PyDateTime::new(
        py,
        year,
        month,
        day,
        (second_of_day / 3_600) as u8,
        (second_of_day / 60 % 60) as u8,
        (second_of_day % 60) as u8,
        (millisecond_of_day % 1_000 * 1_000) as u32,
        Some(&utc),
    )?
    .into_any()
    .unbind())
}

/// The milliseconds in `delta`, rounded down, as `delta // timedelta(milliseconds=1)`
/// counts them.
pub(crate) fn timedelta_milliseconds(delta: &Bound<'_, PyDelta>) -> i64 {
    i64::from(delta.get_days()) * MILLISECONDS_PER_DAY
        + i64::from(delta.get_seconds()) * 1_000
        + i64::from(delta.get_microseconds()) / 1_000
}

static EPOCH: PyOnceLock<Py<PyDateTime>> = PyOnceLock::new();

/// The milliseconds from the Unix epoch to `datetime`, rounded down, as
/// `(datetime - epoch) // timedelta(milliseconds=1)` counts them. The subtraction
/// leaves the UTC offset to `datetime.__sub__`, since a `tzinfo` can be arbitrary
/// Python code. When `datetime` shares the epoch's `tzinfo`, as UTC timestamps do,
/// CPython skips the offsets altogether.
pub(crate) fn timestamp_milliseconds(datetime: &Bound<'_, PyAny>) -> PyResult<i64> {
    let py = datetime.py();
    let epoch = EPOCH.get_or_try_init(py, || -> PyResult<_> {
        let utc = PyTzInfo::utc(py)?;
        Ok(PyDateTime::new(py, 1970, 1, 1, 0, 0, 0, 0, Some(&utc))?.unbind())
    })?;
    let delta = datetime.sub(epoch.bind(py))?.cast_into::<PyDelta>()?;
    Ok(timedelta_milliseconds(&delta))
}

#[cfg(test)]
mod tests {
    use super::*;
    use pyo3::types::PyDict;
    use std::ffi::CString;

    fn with_python<F>(f: F)
    where
        F: for<'py> FnOnce(Python<'py>),
    {
        Python::initialize();
        Python::attach(f);
    }

    fn assert_eq_timedelta_milliseconds(py: Python<'_>, delta: &Bound<'_, PyAny>, ms: i64) {
        let code = CString::new(format!(
            "import datetime; assert delta == datetime.timedelta(milliseconds={ms})"
        ))
        .expect("test code should not contain nul bytes");
        let locals = PyDict::new(py);
        locals.set_item("delta", delta).expect("locals setup");
        py.run(code.as_c_str(), None, Some(&locals))
            .expect("timedelta should match Python constructor");
    }

    fn assert_eq_datetime_from_timestamp_milliseconds(
        py: Python<'_>,
        dt: &Bound<'_, PyAny>,
        timestamp_ms: i64,
    ) {
        let code = CString::new(format!(
            "import datetime; \
             epoch = datetime.datetime.fromtimestamp(0, datetime.UTC); \
             expected = epoch + datetime.timedelta(milliseconds={timestamp_ms}); \
             assert dt == expected, (dt, expected); \
             assert dt.tzinfo is datetime.UTC",
        ))
        .expect("test code should not contain nul bytes");
        let locals = PyDict::new(py);
        locals.set_item("dt", dt).expect("locals setup");
        py.run(code.as_c_str(), None, Some(&locals))
            .expect("datetime should match the epoch plus a timedelta");
    }

    #[test]
    fn timedelta_from_milliseconds_matches_python() {
        with_python(|py| {
            for ms in [
                0,
                1,
                -1,
                1_500,
                -1_500,
                86_400_000,
                -86_400_000,
                200_000_000_000_000,
                -200_000_000_000_000,
            ] {
                let delta = timedelta_from_milliseconds(py, ms)
                    .expect("timedelta construction should succeed");
                let delta = delta.bind(py);
                assert_eq_timedelta_milliseconds(py, &delta, ms);
            }
        });
    }

    #[test]
    fn timedelta_from_milliseconds_rejects_overflow() {
        with_python(|py| {
            let err = timedelta_from_milliseconds(py, i64::MAX)
                .expect_err("extreme milliseconds should fail");
            assert!(err.to_string().contains("overflow"));
        });
    }

    #[test]
    fn datetime_from_timestamp_milliseconds_matches_python() {
        with_python(|py| {
            for timestamp_ms in [
                0,
                1,
                -1,
                999,
                1_500,
                86_399_999,
                86_400_000,
                // 2000-02-29, 2000-03-01 and 2100-03-01.
                951_782_400_000,
                951_868_800_000,
                4_107_542_400_000,
                1_672_531_200_000,
                // Past 2^33 seconds, a float of seconds misses some milliseconds.
                8_796_093_022_207,
                // 0001-01-01 00:00:00.000 and 9999-12-31 23:59:59.999.
                -62_135_596_800_000,
                253_402_300_799_999,
            ] {
                let dt = datetime_from_timestamp_milliseconds(py, timestamp_ms)
                    .expect("datetime construction should succeed");
                let dt = dt.bind(py);
                assert_eq_datetime_from_timestamp_milliseconds(py, &dt, timestamp_ms);
            }
        });
    }

    #[test]
    fn datetime_from_timestamp_milliseconds_rejects_out_of_range() {
        with_python(|py| {
            for timestamp_ms in [
                // A millisecond before 0001-01-01 and after 9999-12-31 23:59:59.999.
                -62_135_596_800_001,
                253_402_300_800_000,
                i64::MIN,
                i64::MAX,
            ] {
                let err = datetime_from_timestamp_milliseconds(py, timestamp_ms)
                    .expect_err("timestamps outside datetime's range should fail");
                assert!(err.is_instance_of::<PyValueError>(py));
            }
        });
    }
}
