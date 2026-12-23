use pyo3::prelude::*;

use crate::readers::{SizedResult, error_buffer_exhausted};

/// Reads values from `data` one after another, as a message's layout prescribes.
pub(crate) struct Cursor<'data> {
    data: &'data [u8],
    position: usize,
}

impl<'data> Cursor<'data> {
    pub(crate) fn new(data: &'data [u8]) -> Self {
        Self { data, position: 0 }
    }

    /// The number of bytes read so far.
    pub(crate) fn position(&self) -> usize {
        self.position
    }

    pub(crate) fn remaining(&self) -> &'data [u8] {
        self.data.get(self.position..).unwrap_or(&[])
    }

    pub(crate) fn read<T, Reader>(&mut self, reader: Reader) -> PyResult<T>
    where
        Reader: FnOnce(&'data [u8]) -> SizedResult<T>,
    {
        let (value, size) = reader(self.remaining())?;
        self.position += size;
        Ok(value)
    }

    pub(crate) fn read_many<T, Reader>(
        &mut self,
        count: usize,
        mut reader: Reader,
    ) -> PyResult<Vec<T>>
    where
        Reader: FnMut(&'data [u8]) -> SizedResult<T>,
    {
        // A bogus count can't make this reserve more than a slot per remaining byte.
        let mut values = Vec::with_capacity(count.min(self.remaining().len()));
        for _ in 0..count {
            values.push(self.read(&mut reader)?);
        }
        Ok(values)
    }

    pub(crate) fn skip(&mut self, size: usize) -> PyResult<()> {
        if self.remaining().len() < size {
            return error_buffer_exhausted();
        }
        self.position += size;
        Ok(())
    }
}
