// SPDX-License-Identifier: LGPL-3.0-only
//! Supplemental host tests for the Isolette Manage Heat Source component.
//! The upstream test API shares mutable application state, so serialize each case.

use crate::bridge::{extern_c_api, thermostat_rt_mhs_mhs_GUMBOX as oracle};
use crate::test::util::test_apis as host;
use data::Isolette_Data_Model::{
    On_Off::{self, Off, Onn},
    Regulator_Mode::{self, Init_Regulator_Mode as Init, Normal_Regulator_Mode as Normal},
    TempWstatus_i, Temp_i, ValueStatus,
};
use serial_test::serial;

fn check_compute(
    mode: Regulator_Mode,
    degrees: i32,
    lower: i32,
    upper: i32,
    prior: On_Off,
    expected: On_Off,
) {
    let reading = TempWstatus_i {
        degrees,
        status: ValueStatus::Valid,
    };
    let lower = Temp_i { degrees: lower };
    let upper = Temp_i { degrees: upper };
    assert!(oracle::compute_CEP_Pre(prior, reading, lower, mode, upper));

    crate::thermostat_rt_mhs_mhs_initialize();
    // Clear the initializer's Off output so a missing compute write fails the test.
    extern_c_api::initialize_test_globals();
    host::put_concrete_inputs_wGSV(prior, reading, lower, upper, mode);
    assert_eq!(host::get_lastCmd(), prior);
    crate::thermostat_rt_mhs_mhs_timeTriggered();

    let output = host::get_heat_control();
    let stored = host::get_lastCmd();
    assert_eq!(output, expected, "heat_control");
    assert_eq!(stored, expected, "lastCmd");
    assert!(oracle::compute_CEP_Post(
        prior, stored, reading, lower, mode, upper, output,
    ));
}

#[test]
#[serial]
fn init_compute_after_on() {
    check_compute(Init, 98, 97, 101, Onn, Off);
}

#[test]
#[serial]
fn lower_keeps_off() {
    check_compute(Normal, 97, 97, 101, Off, Off);
}

#[test]
#[serial]
fn lower_keeps_on() {
    check_compute(Normal, 97, 97, 101, Onn, Onn);
}

#[test]
#[serial]
fn upper_keeps_off() {
    check_compute(Normal, 101, 97, 101, Off, Off);
}

#[test]
#[serial]
fn upper_keeps_on() {
    check_compute(Normal, 101, 97, 101, Onn, Onn);
}

#[test]
#[serial]
fn equal_limits_keep_off() {
    check_compute(Normal, 98, 98, 98, Off, Off);
}

#[test]
#[serial]
fn equal_limits_keep_on() {
    check_compute(Normal, 98, 98, 98, Onn, Onn);
}

#[test]
#[serial]
fn interior_keeps_off() {
    check_compute(Normal, 98, 97, 101, Off, Off);
}
